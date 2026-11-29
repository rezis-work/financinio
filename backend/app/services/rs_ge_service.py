"""Georgia Revenue Service (rs.ge) Multi-Tenant Domain Service.

Handles:
  - Per-user Fernet AES-encrypted RS.ge credentials
  - Live credential verification + Taxpayer Profile + NACE + VAT + 1% IE Eligibility Guard
  - Live Tax Card / Comparison Act (unpaid tax balance, overpayments, penalties)
  - Bank vs. RS.ge Income Reconciliation (Financinio 1% IE entries vs. RS.ge declared income & invoices)
  - Pending Invoices & Waybills Inbox + Confirm / Reject / Draft Invoice with AuditLog
  - Auto-matching RS.ge invoices & waybills to Financinio bank transactions
  - Instant TIN Counterparty Lookup & SMS 2FA Activation
"""

from __future__ import annotations

import base64
import hashlib
import logging
import re
from datetime import date, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.security import sanitize_untrusted_field
from app.core.config import get_settings
from app.models.audit import AuditLog
from app.models.base import utcnow
from app.models.finance import Transaction
from app.models.rs_ge import RsGeConnection, RsGeDocumentLink
from app.models.tax import TaxIncomeEntry
from app.models.user import User
from app.services.rs_ge_client import RsGeClient, RsGeSoapError, extract_rows
from app.services.tax_service import get_or_create_tax_settings

logger = logging.getLogger(__name__)

# Restricted NACE prefixes/keywords that commonly require legal review for Georgia's 1% Small Business regime
_RESTRICTED_1PCT_KEYWORDS = (
    "consult",
    "legal",
    "law",
    "medical",
    "health",
    "architect",
    "gambling",
    "casino",
    "currency exchange",
    "financial intermediation",
    "real estate",
    "კონსულტ",
    "იურიდ",
    "სამედიცინ",
    "აზარტ",
)

INVOICE_STATUS_LABELS: dict[str, str] = {
    "-1": "Deleted",
    "0": "Draft / Saved",
    "1": "Sent (Awaiting Confirmation)",
    "2": "Confirmed",
    "3": "Corrected Primary",
    "4": "Correction Draft",
    "5": "Correction Sent",
    "6": "Cancellation Sent",
    "7": "Cancellation Confirmed",
    "8": "Correction Confirmed",
}

WAYBILL_STATUS_LABELS: dict[str, str] = {
    "0": "Saved",
    "1": "Active",
    "2": "Closed / Delivered",
    "8": "Sent to Transporter",
    "-1": "Deleted",
    "-2": "Cancelled",
}


# --- Fernet Encryption Helpers ---


def _get_fernet() -> Fernet:
    settings = get_settings()
    raw_key = (settings.rs_encryption_key or "").strip()
    if raw_key:
        try:
            return Fernet(raw_key.encode("utf-8"))
        except Exception:
            digest = hashlib.sha256(raw_key.encode("utf-8")).digest()
            return Fernet(base64.urlsafe_b64encode(digest))
    # Derive deterministic domain-separated Fernet key from app secret
    derived = hashlib.sha256(
        f"financinio-rs-ge-cred-v1:{settings.jwt_secret_key}".encode()
    ).digest()
    return Fernet(base64.urlsafe_b64encode(derived))


def encrypt_rs_secret(plaintext: str) -> str:
    return _get_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_rs_secret(ciphertext: str) -> str:
    try:
        return _get_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError(
            "Stored RS.ge credentials could not be decrypted. Please reconnect RS.ge in Tax settings."
        ) from exc


def mask_service_user(su: str) -> str:
    cleaned = su.strip()
    if ":" in cleaned:
        uname, tin = cleaned.split(":", 1)
        u_mask = f"{uname[:2]}***" if len(uname) > 2 else "***"
        return f"{u_mask}:{tin.strip()}"
    return f"{cleaned[:2]}***"


def extract_tin_from_su(su: str) -> str:
    cleaned = su.strip()
    if ":" in cleaned:
        return re.sub(r"\D", "", cleaned.split(":", 1)[1])[:16]
    return re.sub(r"\D", "", cleaned)[:16]


def _to_decimal(val: Any) -> Decimal:
    if val is None or val == "":
        return Decimal("0.00")
    try:
        cleaned = str(val).replace(",", "").replace(" ", "").strip()
        return Decimal(cleaned).quantize(Decimal("0.01"))
    except Exception:
        return Decimal("0.00")


def _to_int(val: Any, default: int = 0) -> int:
    if val is None or val == "":
        return default
    try:
        return int(float(str(val).strip()))
    except Exception:
        return default


def _parse_rs_date(val: Any) -> date | None:
    if not val:
        return None
    s = str(val).strip()
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    m2 = re.search(r"(\d{2})\.(\d{2})\.(\d{4})", s)
    if m2:
        try:
            return date(int(m2.group(3)), int(m2.group(2)), int(m2.group(1)))
        except ValueError:
            return None
    return None


def _pick(d: dict[str, Any], *keys: str) -> Any:
    lower_map = {k.lower(): v for k, v in d.items()}
    for k in keys:
        v = lower_map.get(k.lower())
        if v is not None and v != "":
            return v
    return None


def _is_auth_error(payload: Any) -> bool:
    txt = str(payload or "").lower()
    return any(
        needle in txt
        for needle in (
            "authorization",
            "not authorized",
            "access denied",
            "sms",
            "ავტორიზაცი",
            "არ აქვს უფლება",
            "აქტივაცი",
        )
    )


def evaluate_ie_eligibility_guard(
    *,
    is_vat_payer: bool | None,
    nace_codes: list[dict[str, Any]],
    taxpayer_status: str | None,
) -> dict[str, Any]:
    """Check Georgian 1% Small Business eligibility flags from official RS.ge taxpayer data."""
    warnings: list[str] = []
    if is_vat_payer is True:
        warnings.append(
            "RS.ge shows active VAT payer status — confirm your Georgian-source vs. export service VAT rules alongside 1% IE reporting."
        )
    if taxpayer_status and any(
        w in taxpayer_status.lower() for w in ("suspend", "inactive", "liquidat", "შეჩერ", "უქმ")
    ):
        warnings.append(f"RS.ge taxpayer status is '{taxpayer_status}' — verify active IE registration.")
    for item in nace_codes:
        desc = f"{item.get('code', '')} {item.get('name', '')}".lower()
        if any(kw in desc for kw in _RESTRICTED_1PCT_KEYWORDS):
            warnings.append(
                f"NACE activity '{item.get('code') or item.get('name')}' may fall under Georgia's restricted 1% Small Business list — verify with an accountant."
            )
            break

    return {
        "status": "review_recommended" if warnings else "ok",
        "warnings": warnings,
    }


async def get_rs_connection(db: AsyncSession, user: User) -> RsGeConnection | None:
    return await db.scalar(select(RsGeConnection).where(RsGeConnection.user_id == user.id))


async def build_client_for_user(db: AsyncSession, user: User) -> tuple[RsGeClient, RsGeConnection]:
    conn = await get_rs_connection(db, user)
    if conn is None or not conn.is_connected:
        raise ValueError("RS.ge is not connected yet. Connect your service sub-user in Tax → RS.ge Portal.")
    su = decrypt_rs_secret(conn.su_encrypted)
    sp = decrypt_rs_secret(conn.sp_encrypted)
    return RsGeClient(su=su, sp=sp, user_id=conn.rs_user_id), conn


def serialize_connection_status(conn: RsGeConnection | None) -> dict[str, Any]:
    if conn is None or not conn.is_connected:
        return {
            "connected": False,
            "service_user_masked": None,
            "tin": None,
            "rs_user_id": 0,
            "un_id": None,
            "taxpayer_name": None,
            "legal_form": None,
            "taxpayer_status": None,
            "is_vat_payer": None,
            "address": None,
            "nace_codes": [],
            "sms_2fa_activated": False,
            "eligibility_guard": {"status": "ok", "warnings": []},
            "last_verified_at": None,
            "last_synced_at": None,
            "last_error": None,
            "cached_snapshot": {},
        }
    return {
        "connected": True,
        "service_user_masked": conn.service_user_masked,
        "tin": conn.tin,
        "rs_user_id": conn.rs_user_id,
        "un_id": conn.un_id,
        "taxpayer_name": conn.taxpayer_name,
        "legal_form": conn.legal_form,
        "taxpayer_status": conn.taxpayer_status,
        "is_vat_payer": conn.is_vat_payer,
        "address": conn.address,
        "nace_codes": conn.nace_codes or [],
        "sms_2fa_activated": conn.sms_2fa_activated,
        "eligibility_guard": evaluate_ie_eligibility_guard(
            is_vat_payer=conn.is_vat_payer,
            nace_codes=conn.nace_codes or [],
            taxpayer_status=conn.taxpayer_status,
        ),
        "last_verified_at": conn.last_verified_at.isoformat() if conn.last_verified_at else None,
        "last_synced_at": conn.last_synced_at.isoformat() if conn.last_synced_at else None,
        "last_error": conn.last_error,
        "cached_snapshot": conn.cached_snapshot or {},
    }


# --- 1. Connect / Verify / Disconnect ---


def _parse_public_tp_info(raw: Any, fallback_name: str | None = None) -> dict[str, Any]:
    rows = extract_rows(raw)
    row = rows[0] if rows else (raw if isinstance(raw, dict) else {})
    name = _pick(row, "NAME", "FULL_NAME", "ORG_NAME", "TAXPAYER_NAME", "S_NAME") or fallback_name
    legal_form = _pick(row, "LEGAL_FORM", "ORG_FORM", "TYPE_NAME", "FORM")
    status_txt = _pick(row, "STATUS", "STATUS_NAME", "STATE")
    address = _pick(row, "ADDRESS", "LEGAL_ADDRESS", "FACT_ADDRESS")
    vat_raw = _pick(row, "VAT", "IS_VAT", "VAT_PAYER", "DRG", "IS_DRG")
    is_vat: bool | None = None
    if vat_raw is not None:
        v_low = str(vat_raw).strip().lower()
        if v_low in ("1", "true", "yes", "კი", "active", "vat"):
            is_vat = True
        elif v_low in ("0", "false", "no", "არა", "none"):
            is_vat = False
    return {
        "name": sanitize_untrusted_field(str(name), max_chars=220) if name else None,
        "legal_form": sanitize_untrusted_field(str(legal_form), max_chars=120) if legal_form else None,
        "status": sanitize_untrusted_field(str(status_txt), max_chars=80) if status_txt else None,
        "address": sanitize_untrusted_field(str(address), max_chars=280) if address else None,
        "is_vat_payer": is_vat,
    }


def _parse_nace_rows(raw: Any) -> list[dict[str, Any]]:
    rows = extract_rows(raw)
    out: list[dict[str, Any]] = []
    for r in rows[:10]:
        code = _pick(r, "NACE_CODE", "CODE", "ACTIVITY_CODE")
        name = _pick(r, "NACE_NAME", "NAME", "ACTIVITY_NAME", "DESCRIPTION")
        if code or name:
            out.append(
                {
                    "code": sanitize_untrusted_field(str(code or ""), max_chars=32),
                    "name": sanitize_untrusted_field(str(name or ""), max_chars=180),
                }
            )
    return out


async def connect_rs_ge(
    db: AsyncSession,
    user: User,
    *,
    su: str,
    sp: str,
    rs_user_id: int = 0,
    client_override: RsGeClient | None = None,
) -> dict[str, Any]:
    """Verify RS.ge credentials live, fetch taxpayer profile + NACE, and store encrypted."""
    su_clean = su.strip()
    sp_clean = sp.strip()
    if ":" not in su_clean:
        raise ValueError("RS.ge service username must be in `username:TIN` format (e.g. `myuser:123456789`).")

    tin = extract_tin_from_su(su_clean)
    if len(tin) < 6:
        raise ValueError("Could not extract a valid TIN after `:` in service username.")

    client = client_override or RsGeClient(su=su_clean, sp=sp_clean, user_id=rs_user_id)

    # 1. Verify WayBill service user
    verify_res = await client.check_service_user()
    ok_flag = False
    resolved_un_id: int | None = None
    resolved_s_user_id = rs_user_id

    if isinstance(verify_res, dict):
        raw_ok = _pick(verify_res, "chek_service_userResult", "Result", "result")
        ok_flag = str(raw_ok).strip().lower() in ("true", "1")
        un_val = _to_int(_pick(verify_res, "un_id", "UN_ID"), 0)
        if un_val > 0:
            resolved_un_id = un_val
        su_val = _to_int(_pick(verify_res, "s_user_id", "S_USER_ID"), 0)
        if su_val > 0 and resolved_s_user_id == 0:
            resolved_s_user_id = su_val
    elif str(verify_res).strip().lower() in ("true", "1"):
        ok_flag = True

    if not ok_flag:
        raise ValueError(
            "RS.ge rejected those service credentials (`chek_service_user` failed). Check your `username:TIN` and password."
        )

    client.user_id = resolved_s_user_id

    # 2. Resolve NTOS un_id if not yet known
    if resolved_un_id is None:
        try:
            if resolved_s_user_id > 0:
                un_raw = await client.get_un_id_from_user_id()
                un_val = _to_int(
                    _pick(un_raw, "get_un_id_from_user_idResult", "un_id")
                    if isinstance(un_raw, dict)
                    else un_raw,
                    0,
                )
                if un_val > 0:
                    resolved_un_id = un_val
            if resolved_un_id is None:
                un_raw2 = await client.get_un_id_from_tin(tin)
                un_val2 = _to_int(
                    _pick(un_raw2, "get_un_id_from_tinResult", "un_id")
                    if isinstance(un_raw2, dict)
                    else un_raw2,
                    0,
                )
                if un_val2 > 0:
                    resolved_un_id = un_val2
        except Exception as exc:
            logger.info("Optional NTOS un_id lookup skipped during connect: %s", exc)

    # 3. Fetch public taxpayer info + name + NACE codes
    fallback_name: str | None = None
    try:
        name_raw = await client.get_name_from_tin(tin)
        if isinstance(name_raw, str) and name_raw.strip():
            fallback_name = name_raw.strip()
        elif isinstance(name_raw, dict):
            fallback_name = str(_pick(name_raw, "get_name_from_tinResult", "NAME") or "").strip() or None
    except Exception:
        pass

    tp_profile = {"name": fallback_name, "legal_form": None, "status": None, "address": None, "is_vat_payer": None}
    try:
        pub_raw = await client.get_tp_info_public(tin)
        tp_profile = _parse_public_tp_info(pub_raw, fallback_name=fallback_name)
    except Exception as exc:
        logger.info("GetTPInfoPublic optional enrichment failed: %s", exc)

    nace_codes: list[dict[str, Any]] = []
    try:
        nace_raw = await client.get_payer_nace_info(tin)
        if not _is_auth_error(nace_raw):
            nace_codes = _parse_nace_rows(nace_raw)
    except Exception:
        pass

    # 4. Upsert encrypted connection
    conn = await get_rs_connection(db, user)
    now = utcnow()
    if conn is None:
        conn = RsGeConnection(
            user_id=user.id,
            su_encrypted=encrypt_rs_secret(su_clean),
            sp_encrypted=encrypt_rs_secret(sp_clean),
            service_user_masked=mask_service_user(su_clean),
            tin=tin,
            rs_user_id=resolved_s_user_id,
            un_id=resolved_un_id,
            taxpayer_name=tp_profile["name"],
            legal_form=tp_profile["legal_form"],
            taxpayer_status=tp_profile["status"],
            is_vat_payer=tp_profile["is_vat_payer"],
            address=tp_profile["address"],
            nace_codes=nace_codes,
            is_connected=True,
            last_verified_at=now,
            last_error=None,
            cached_snapshot={},
        )
        db.add(conn)
    else:
        conn.su_encrypted = encrypt_rs_secret(su_clean)
        conn.sp_encrypted = encrypt_rs_secret(sp_clean)
        conn.service_user_masked = mask_service_user(su_clean)
        conn.tin = tin
        conn.rs_user_id = resolved_s_user_id
        conn.un_id = resolved_un_id
        conn.taxpayer_name = tp_profile["name"] or conn.taxpayer_name
        conn.legal_form = tp_profile["legal_form"] or conn.legal_form
        conn.taxpayer_status = tp_profile["status"] or conn.taxpayer_status
        conn.is_vat_payer = tp_profile["is_vat_payer"]
        conn.address = tp_profile["address"] or conn.address
        conn.nace_codes = nace_codes
        conn.is_connected = True
        conn.last_verified_at = now
        conn.last_error = None

    # Sync TIN into TaxSettings automatically
    tax_settings = await get_or_create_tax_settings(db, user)
    if not tax_settings.taxpayer_id:
        tax_settings.taxpayer_id = tin

    db.add(
        AuditLog(
            user_id=user.id,
            action="rs_ge.connected",
            resource_type="rs_ge_connection",
            resource_id=tin,
            details={"tin": tin, "un_id": resolved_un_id, "vat": tp_profile["is_vat_payer"]},
        )
    )
    await db.commit()
    await db.refresh(conn)
    return serialize_connection_status(conn)


async def disconnect_rs_ge(db: AsyncSession, user: User) -> dict[str, Any]:
    conn = await get_rs_connection(db, user)
    if conn is not None:
        tin = conn.tin
        await db.delete(conn)
        db.add(
            AuditLog(
                user_id=user.id,
                action="rs_ge.disconnected",
                resource_type="rs_ge_connection",
                resource_id=tin,
                details={"tin": tin},
            )
        )
        await db.commit()
    return serialize_connection_status(None)


# --- 2. Normalize RS.ge Invoices & Waybills ---


def _normalize_invoice(row: dict[str, Any], direction: str, *, needs_action: bool = False) -> dict[str, Any]:
    inv_id = str(_pick(row, "ID", "INVOIS_ID", "INV_ID", "INVOICE_ID") or "")
    seria = str(_pick(row, "F_SERIES", "SERIA") or "").strip()
    num = str(_pick(row, "F_NUMBER", "NUMBER", "INVOICE_NO") or "").strip()
    doc_no = f"{seria}-{num}".strip("-") if (seria or num) else (f"INV-{inv_id}" if inv_id else "Invoice")
    status_code = str(_pick(row, "STATUS", "STAT") or "0")
    amt = _to_decimal(_pick(row, "FULL_AMOUNT", "TANXA", "AMOUNT", "SUM_AMOUNT", "TOTAL"))
    dt = _parse_rs_date(_pick(row, "OPERATION_DT", "OPERATION_DATE", "REG_DT", "CREATE_DATE", "LAST_UPDATE_DATE"))
    cp_tin = str(
        _pick(
            row,
            "BUYER_TIN" if direction == "seller" else "SELLER_TIN",
            "SA_IDENT_NO",
            "TIN",
        )
        or ""
    ).strip() or None
    cp_name = str(
        _pick(
            row,
            "BUYER_NAME" if direction == "seller" else "SELLER_NAME",
            "ORG_NAME",
            "DESC",
            "NAME",
        )
        or ""
    ).strip() or None
    return {
        "doc_kind": "invoice",
        "rs_doc_id": inv_id,
        "doc_number": sanitize_untrusted_field(doc_no, max_chars=80),
        "direction": direction,
        "counterparty_tin": sanitize_untrusted_field(cp_tin, max_chars=32) if cp_tin else None,
        "counterparty_name": sanitize_untrusted_field(cp_name, max_chars=200) if cp_name else None,
        "doc_date": dt.isoformat() if dt else None,
        "amount_gel": f"{amt:.2f}",
        "status_code": status_code,
        "status_label": INVOICE_STATUS_LABELS.get(status_code, f"Status {status_code}"),
        "needs_action": needs_action or (direction == "buyer" and status_code in ("1", "5", "6")),
    }


def _normalize_waybill(row: dict[str, Any], direction: str, *, needs_action: bool = False) -> dict[str, Any]:
    wb_id = str(_pick(row, "ID", "WAYBILL_ID") or "")
    wb_no = str(_pick(row, "WAYBILL_NUMBER", "NUMBER") or "").strip() or (f"WB-{wb_id}" if wb_id else "WayBill")
    status_code = str(_pick(row, "STATUS") or "0")
    is_conf = str(_pick(row, "IS_CONFIRMED") or "0")
    amt = _to_decimal(_pick(row, "FULL_AMOUNT", "AMOUNT", "SUM_AMOUNT"))
    dt = _parse_rs_date(_pick(row, "CREATE_DATE", "BEGIN_DATE", "DELIVERY_DATE", "CLOSE_DATE"))
    cp_tin = str(
        _pick(
            row,
            "BUYER_TIN" if direction == "seller" else "SELLER_TIN",
            "TIN",
        )
        or ""
    ).strip() or None
    cp_name = str(
        _pick(
            row,
            "BUYER_NAME" if direction == "seller" else "SELLER_NAME",
            "NAME",
        )
        or ""
    ).strip() or None
    return {
        "doc_kind": "waybill",
        "rs_doc_id": wb_id,
        "doc_number": sanitize_untrusted_field(wb_no, max_chars=80),
        "direction": direction,
        "counterparty_tin": sanitize_untrusted_field(cp_tin, max_chars=32) if cp_tin else None,
        "counterparty_name": sanitize_untrusted_field(cp_name, max_chars=200) if cp_name else None,
        "doc_date": dt.isoformat() if dt else None,
        "amount_gel": f"{amt:.2f}",
        "status_code": status_code,
        "status_label": WAYBILL_STATUS_LABELS.get(status_code, f"Status {status_code}"),
        "is_confirmed": is_conf == "1",
        "needs_action": needs_action or (direction == "buyer" and is_conf == "0" and status_code in ("1", "2")),
    }


def _parse_comparison_act(comp_raw: Any, quick_raw: Any) -> dict[str, Any]:
    """Extract tax balance, overpayments, and penalties/markups from RS.ge Comparison Act & QuickCash."""
    unpaid_tax = Decimal("0.00")
    overpayment = Decimal("0.00")
    penalties = Decimal("0.00")
    needs_sms_2fa = False
    line_items: list[dict[str, Any]] = []

    if _is_auth_error(comp_raw):
        needs_sms_2fa = True
    else:
        for row in extract_rows(comp_raw):
            desc = sanitize_untrusted_field(
                str(_pick(row, "DESC", "TAX_NAME", "NAME", "DESCRIPTION", "TYPE") or "Tax Balance"),
                max_chars=120,
            )
            debt = _to_decimal(_pick(row, "DEBT", "UNPAID", "BALANCE", "ARREARS", "DAVALIANEBA", "SALDO"))
            over = _to_decimal(_pick(row, "OVERPAYMENT", "ZEDMETOBA", "CREDIT"))
            pen = _to_decimal(_pick(row, "PENALTY", "FINE", "MARKUP", "SAURAVI", "JARIMA"))
            if debt > 0:
                unpaid_tax += debt
            elif debt < 0:
                overpayment += abs(debt)
            if over > 0:
                overpayment += over
            if pen > 0:
                penalties += pen
            if debt != 0 or over != 0 or pen != 0:
                line_items.append(
                    {
                        "label": desc,
                        "unpaid_gel": f"{max(Decimal('0.00'), debt):.2f}",
                        "overpayment_gel": f"{(over if over > 0 else max(Decimal('0.00'), -debt)):.2f}",
                        "penalty_gel": f"{pen:.2f}",
                    }
                )

    quick_summary: dict[str, Any] = {}
    if not _is_auth_error(quick_raw):
        q_rows = extract_rows(quick_raw)
        if q_rows:
            q0 = q_rows[0]
            quick_summary = {
                "income_declared_gel": f"{_to_decimal(_pick(q0, 'INCOME_AMOUNT', 'DECLARED_INCOME', 'INCOME')):.2f}",
                "vat_declared_gel": f"{_to_decimal(_pick(q0, 'VAT_AMOUNT', 'DRG')):.2f}",
                "comparison_balance_gel": f"{_to_decimal(_pick(q0, 'COMP_BALANCE', 'BALANCE', 'DEBT')):.2f}",
            }
            if unpaid_tax == 0:
                cb = _to_decimal(_pick(q0, "COMP_BALANCE", "DEBT"))
                if cb > 0:
                    unpaid_tax = cb

    return {
        "unpaid_tax_gel": f"{unpaid_tax:.2f}",
        "overpayment_gel": f"{overpayment:.2f}",
        "penalties_gel": f"{penalties:.2f}",
        "net_liability_gel": f"{(unpaid_tax + penalties - overpayment):.2f}",
        "needs_sms_2fa": needs_sms_2fa,
        "line_items": line_items[:12],
        "quick_cash": quick_summary,
    }


# --- 3. Live Overview + Bank vs. RS.ge Reconciliation ---


async def get_rs_ge_overview(
    db: AsyncSession,
    user: User,
    *,
    year: int | None = None,
    client_override: RsGeClient | None = None,
) -> dict[str, Any]:
    """Fetch live RS.ge Tax Card, Reconciliation, Pending Inbox, and Z-Report totals."""
    target_year = year or date.today().year
    conn = await get_rs_connection(db, user)
    if conn is None or not conn.is_connected:
        return {
            "connected": False,
            "connection": serialize_connection_status(None),
            "tax_card": None,
            "reconciliation": None,
            "pending_invoices": [],
            "pending_waybills": [],
            "z_report_total_gel": "0.00",
            "synced_documents_count": 0,
            "matched_documents_count": 0,
        }

    client = client_override or RsGeClient(
        su=decrypt_rs_secret(conn.su_encrypted),
        sp=decrypt_rs_secret(conn.sp_encrypted),
        user_id=conn.rs_user_id,
    )

    today = date.today()
    start_iso = f"{target_year}-01-01T00:00:00"
    end_iso = f"{target_year}-12-31T23:59:59"
    recent_start = (today - timedelta(days=60)).isoformat()
    recent_end = today.isoformat()

    # 1. Tax Card (Comparison Act + QuickCash)
    comp_raw: Any = None
    quick_raw: Any = None
    try:
        comp_raw = await client.get_comp_act_new(conn.tin, start_iso, end_iso)
    except RsGeSoapError as exc:
        comp_raw = str(exc)
    try:
        quick_raw = await client.get_quick_cash_info()
    except RsGeSoapError as exc:
        quick_raw = str(exc)

    tax_card = _parse_comparison_act(comp_raw, quick_raw)

    # 2. Official Declared Income + Z-Report Cash Register Sum
    rs_declared_income = Decimal("0.00")
    try:
        inc_raw = await client.get_income_amount(target_year)
        if not _is_auth_error(inc_raw):
            rows = extract_rows(inc_raw)
            if rows:
                rs_declared_income = sum(
                    (_to_decimal(_pick(r, "AMOUNT", "INCOME_AMOUNT", "TOTAL", "SUM")) for r in rows),
                    Decimal("0.00"),
                )
            elif not isinstance(inc_raw, dict):
                rs_declared_income = _to_decimal(inc_raw)
    except Exception:
        pass

    z_total = Decimal("0.00")
    try:
        z_raw = await client.get_z_report_sum(start_iso, end_iso)
        if not _is_auth_error(z_raw):
            z_rows = extract_rows(z_raw)
            if z_rows:
                z_total = sum(
                    (_to_decimal(_pick(r, "SUM", "AMOUNT", "TOTAL", "CASH_AMOUNT", "CARD_AMOUNT")) for r in z_rows),
                    Decimal("0.00"),
                )
            elif not isinstance(z_raw, dict):
                z_total = _to_decimal(z_raw)
    except Exception:
        pass

    # 3. Seller Invoices YTD (for reconciliation) + Pending Buyer/Seller Invoices needing action
    pending_invoices: list[dict[str, Any]] = []
    seller_invoiced_ytd = Decimal("0.00")
    if conn.un_id:
        try:
            buyer_r = await client.get_buyer_invoices_r(conn.un_id, status=1)
            for r in extract_rows(buyer_r):
                item = _normalize_invoice(r, "buyer", needs_action=True)
                if item["rs_doc_id"]:
                    pending_invoices.append(item)
        except Exception as exc:
            logger.info("RS.ge get_buyer_invoices_r skipped: %s", exc)

        try:
            seller_ytd_raw = await client.get_seller_invoices(
                conn.un_id, op_s_dt=start_iso, op_e_dt=end_iso
            )
            for r in extract_rows(seller_ytd_raw):
                inv = _normalize_invoice(r, "seller")
                if inv["status_code"] not in ("-1", "7"):
                    seller_invoiced_ytd += Decimal(inv["amount_gel"])
        except Exception as exc:
            logger.info("RS.ge get_seller_invoices skipped: %s", exc)

    # 4. Pending Unconfirmed Buyer Waybills
    pending_waybills: list[dict[str, Any]] = []
    try:
        wb_r = await client.get_buyer_waybills_ex(
            create_date_s=recent_start, create_date_e=recent_end, is_confirmed=0
        )
        for r in extract_rows(wb_r):
            item = _normalize_waybill(r, "buyer", needs_action=True)
            if item["rs_doc_id"] and item["status_code"] not in ("-1", "-2"):
                pending_waybills.append(item)
    except Exception as exc:
        logger.info("RS.ge get_buyer_waybills_ex skipped: %s", exc)

    # 5. Bank vs. RS.ge Income Reconciliation
    ie_entries = (
        await db.scalars(
            select(TaxIncomeEntry).where(
                TaxIncomeEntry.user_id == user.id,
                TaxIncomeEntry.received_date >= date(target_year, 1, 1),
                TaxIncomeEntry.received_date <= date(target_year, 12, 31),
            )
        )
    ).all()
    financinio_ytd_gel = sum((e.gel_amount for e in ie_entries), Decimal("0.00"))
    rs_reference_gel = max(rs_declared_income, seller_invoiced_ytd + z_total)
    variance_gel = (financinio_ytd_gel - rs_reference_gel).quantize(Decimal("0.01"))

    if rs_reference_gel == 0 and financinio_ytd_gel == 0:
        recon_status = "no_data"
        recon_note = "Log or sync client inflows to reconcile against RS.ge."
    elif rs_reference_gel == 0:
        recon_status = "rs_pending"
        recon_note = (
            f"Financinio tracks ₾{financinio_ytd_gel:,.2f} YTD turnover; RS.ge shows ₾0.00 declared/invoiced yet (normal for foreign USD/EUR freelance inflows prior to monthly 1% filing)."
        )
    elif abs(variance_gel) <= Decimal("5.00"):
        recon_status = "matched"
        recon_note = "Financinio bank inflows match RS.ge official declared/invoiced turnover within ₾5."
    elif variance_gel > 0:
        recon_status = "undeclared_gap"
        recon_note = (
            f"Financinio shows ₾{variance_gel:,.2f} more turnover than RS.ge — remember to declare this before the 15th deadline."
        )
    else:
        recon_status = "rs_higher"
        recon_note = (
            f"RS.ge shows ₾{abs(variance_gel):,.2f} more than Financinio entries — sync bank inflows or log cash/Z-report income."
        )

    # Count synced & matched docs in DB
    all_links = (
        await db.scalars(select(RsGeDocumentLink).where(RsGeDocumentLink.user_id == user.id))
    ).all()
    matched_count = sum(1 for d in all_links if d.transaction_id is not None)

    # Save cached snapshot for Notification Bell & fast status reads
    snapshot = {
        "year": target_year,
        "unpaid_tax_gel": tax_card["unpaid_tax_gel"],
        "overpayment_gel": tax_card["overpayment_gel"],
        "penalties_gel": tax_card["penalties_gel"],
        "rs_declared_income_gel": f"{rs_declared_income:.2f}",
        "seller_invoiced_ytd_gel": f"{seller_invoiced_ytd:.2f}",
        "z_report_total_gel": f"{z_total:.2f}",
        "pending_invoices_count": len(pending_invoices),
        "pending_waybills_count": len(pending_waybills),
        "needs_sms_2fa": tax_card["needs_sms_2fa"],
        "synced_at": utcnow().isoformat(),
    }
    conn.cached_snapshot = snapshot
    conn.last_synced_at = utcnow()
    conn.last_error = None
    await db.commit()
    await db.refresh(conn)

    return {
        "connected": True,
        "connection": serialize_connection_status(conn),
        "tax_card": tax_card,
        "reconciliation": {
            "year": target_year,
            "financinio_ytd_gel": f"{financinio_ytd_gel:.2f}",
            "rs_declared_income_gel": f"{rs_declared_income:.2f}",
            "rs_seller_invoiced_gel": f"{seller_invoiced_ytd:.2f}",
            "rs_z_report_gel": f"{z_total:.2f}",
            "rs_reference_total_gel": f"{rs_reference_gel:.2f}",
            "variance_gel": f"{variance_gel:.2f}",
            "status": recon_status,
            "note": recon_note,
        },
        "pending_invoices": pending_invoices[:25],
        "pending_waybills": pending_waybills[:25],
        "z_report_total_gel": f"{z_total:.2f}",
        "synced_documents_count": len(all_links),
        "matched_documents_count": matched_count,
    }


# --- 4. Instant TIN Counterparty Lookup ---


async def lookup_tin(
    db: AsyncSession,
    user: User,
    tin: str,
    *,
    client_override: RsGeClient | None = None,
) -> dict[str, Any]:
    clean_tin = re.sub(r"\D", "", tin.strip())
    if len(clean_tin) < 6 or len(clean_tin) > 15:
        raise ValueError("Georgian TIN / Personal ID must be 9 to 11 digits.")

    if client_override is not None:
        client = client_override
    else:
        client, _ = await build_client_for_user(db, user)

    fallback_name: str | None = None
    try:
        name_res = await client.get_name_from_tin(clean_tin)
        if isinstance(name_res, str) and name_res.strip():
            fallback_name = name_res.strip()
        elif isinstance(name_res, dict):
            fallback_name = str(_pick(name_res, "get_name_from_tinResult", "NAME") or "").strip() or None
    except Exception:
        pass

    profile = {"name": fallback_name, "legal_form": None, "status": None, "address": None, "is_vat_payer": None}
    try:
        pub = await client.get_tp_info_public(clean_tin)
        profile = _parse_public_tp_info(pub, fallback_name=fallback_name)
    except Exception:
        pass

    phone: str | None = None
    email: str | None = None
    try:
        contacts = await client.get_tp_contacts(clean_tin)
        c_rows = extract_rows(contacts)
        if c_rows:
            phone = sanitize_untrusted_field(str(_pick(c_rows[0], "PHONE", "MOBILE", "TEL") or ""), max_chars=40) or None
            email = sanitize_untrusted_field(str(_pick(c_rows[0], "EMAIL", "MAIL") or ""), max_chars=120) or None
    except Exception:
        pass

    un_id: int | None = None
    try:
        un_raw = await client.get_un_id_from_tin(clean_tin)
        val = _to_int(
            _pick(un_raw, "get_un_id_from_tinResult", "un_id") if isinstance(un_raw, dict) else un_raw,
            0,
        )
        if val > 0:
            un_id = val
    except Exception:
        pass

    return {
        "tin": clean_tin,
        "found": bool(profile["name"]),
        "name": profile["name"],
        "legal_form": profile["legal_form"],
        "status": profile["status"],
        "is_vat_payer": profile["is_vat_payer"],
        "address": profile["address"],
        "phone": phone,
        "email": email,
        "un_id": un_id,
    }


# --- 5. Sync & Auto-Match RS.ge Invoices/Waybills to Bank Transactions ---


def _serialize_doc_link(doc: RsGeDocumentLink) -> dict[str, Any]:
    return {
        "id": str(doc.id),
        "transaction_id": str(doc.transaction_id) if doc.transaction_id else None,
        "doc_kind": doc.doc_kind,
        "rs_doc_id": doc.rs_doc_id,
        "doc_number": doc.doc_number,
        "direction": doc.direction,
        "counterparty_tin": doc.counterparty_tin,
        "counterparty_name": doc.counterparty_name,
        "doc_date": doc.doc_date.isoformat() if doc.doc_date else None,
        "amount_gel": f"{doc.amount_gel:.2f}",
        "status_code": doc.status_code,
        "status_label": doc.status_label,
        "needs_action": doc.needs_action,
        "match_confidence": float(doc.match_confidence) if doc.match_confidence is not None else None,
        "raw_summary": doc.raw_summary or {},
    }


async def sync_and_match_rs_documents(
    db: AsyncSession,
    user: User,
    *,
    days: int = 90,
    client_override: RsGeClient | None = None,
) -> dict[str, Any]:
    """Pull RS.ge invoices & waybills for the last `days` and auto-match to Financinio transactions."""
    if client_override is not None:
        conn = await get_rs_connection(db, user)
        if conn is None:
            raise ValueError("RS.ge is not connected.")
        client = client_override
    else:
        client, conn = await build_client_for_user(db, user)

    today = date.today()
    start_d = today - timedelta(days=days)
    start_dt = f"{start_d.isoformat()}T00:00:00"
    end_dt = f"{today.isoformat()}T23:59:59"

    fetched: list[dict[str, Any]] = []

    if conn.un_id:
        for direction, fn in (
            ("seller", client.get_seller_invoices),
            ("buyer", client.get_buyer_invoices),
        ):
            try:
                raw = await fn(conn.un_id, op_s_dt=start_dt, op_e_dt=end_dt)
                for row in extract_rows(raw):
                    item = _normalize_invoice(row, direction)
                    if item["rs_doc_id"]:
                        fetched.append(item)
            except Exception as exc:
                logger.info("RS.ge %s invoices sync skipped: %s", direction, exc)

    for direction, fn in (
        ("seller", client.get_waybills),
        ("buyer", client.get_buyer_waybills),
    ):
        try:
            raw = await fn(create_date_s=start_d.isoformat(), create_date_e=today.isoformat())
            for row in extract_rows(raw):
                item = _normalize_waybill(row, direction)
                if item["rs_doc_id"]:
                    fetched.append(item)
        except Exception as exc:
            logger.info("RS.ge %s waybills sync skipped: %s", direction, exc)

    # Load candidate Financinio transactions in window
    txs = (
        await db.scalars(
            select(Transaction).where(
                Transaction.user_id == user.id,
                Transaction.is_transfer.is_(False),
                Transaction.parent_transaction_id.is_(None),
                Transaction.occurred_at >= start_d - timedelta(days=7),
            )
        )
    ).all()

    synced = 0
    matched = 0

    for item in fetched:
        existing = await db.scalar(
            select(RsGeDocumentLink).where(
                RsGeDocumentLink.user_id == user.id,
                RsGeDocumentLink.doc_kind == item["doc_kind"],
                RsGeDocumentLink.rs_doc_id == item["rs_doc_id"],
            )
        )
        doc_date = _parse_rs_date(item.get("doc_date"))
        amt_gel = Decimal(item["amount_gel"])

        # Auto-match logic: direction match (seller->inflow, buyer->outflow) + amount tolerance + date window
        best_tx: Transaction | None = None
        best_conf = Decimal("0.00")
        if amt_gel > 0:
            expected_dir = "inflow" if item["direction"] == "seller" else "outflow"
            cp_tokens = {
                tok
                for tok in re.findall(r"[a-zA-Z0-9\u10a0-\u10ff]{3,}", (item.get("counterparty_name") or "").lower())
            }
            for tx in txs:
                if tx.direction != expected_dir:
                    continue
                tx_amt = tx.amount if tx.currency.upper() == "GEL" else (tx.base_amount or tx.amount)
                diff = abs(tx_amt - amt_gel)
                tol = max(Decimal("0.50"), amt_gel * Decimal("0.02"))
                if diff > tol:
                    continue
                date_delta = abs((tx.occurred_at - doc_date).days) if doc_date else 3
                if date_delta > 6:
                    continue
                score = Decimal("0.75")
                if diff <= Decimal("0.05"):
                    score += Decimal("0.10")
                if date_delta <= 1:
                    score += Decimal("0.08")
                m_low = tx.merchant_clean.lower()
                if cp_tokens and any(tok in m_low for tok in cp_tokens):
                    score += Decimal("0.06")
                score = min(Decimal("0.99"), score)
                if score > best_conf:
                    best_conf = score
                    best_tx = tx

        if existing is None:
            doc = RsGeDocumentLink(
                user_id=user.id,
                transaction_id=best_tx.id if best_tx else None,
                doc_kind=item["doc_kind"],
                rs_doc_id=item["rs_doc_id"],
                doc_number=item.get("doc_number"),
                direction=item["direction"],
                counterparty_tin=item.get("counterparty_tin"),
                counterparty_name=item.get("counterparty_name"),
                doc_date=doc_date,
                amount_gel=amt_gel,
                status_code=item.get("status_code"),
                status_label=item.get("status_label"),
                needs_action=bool(item.get("needs_action")),
                match_confidence=best_conf if best_tx else None,
                raw_summary=item,
            )
            db.add(doc)
        else:
            existing.doc_number = item.get("doc_number") or existing.doc_number
            existing.counterparty_tin = item.get("counterparty_tin") or existing.counterparty_tin
            existing.counterparty_name = item.get("counterparty_name") or existing.counterparty_name
            existing.doc_date = doc_date or existing.doc_date
            existing.amount_gel = amt_gel
            existing.status_code = item.get("status_code")
            existing.status_label = item.get("status_label")
            existing.needs_action = bool(item.get("needs_action"))
            existing.raw_summary = item
            if existing.transaction_id is None and best_tx is not None:
                existing.transaction_id = best_tx.id
                existing.match_confidence = best_conf

        synced += 1
        if best_tx is not None:
            matched += 1

    conn.last_synced_at = utcnow()
    await db.commit()

    all_docs = (
        await db.scalars(
            select(RsGeDocumentLink)
            .where(RsGeDocumentLink.user_id == user.id)
            .order_by(RsGeDocumentLink.doc_date.desc().nulls_last(), RsGeDocumentLink.created_at.desc())
            .limit(100)
        )
    ).all()

    return {
        "synced_count": synced,
        "newly_matched_count": matched,
        "total_stored": len(all_docs),
        "documents": [_serialize_doc_link(d) for d in all_docs],
    }


async def list_rs_documents(
    db: AsyncSession,
    user: User,
    *,
    transaction_id: UUID | None = None,
    doc_kind: str | None = None,
) -> list[dict[str, Any]]:
    stmt = select(RsGeDocumentLink).where(RsGeDocumentLink.user_id == user.id)
    if transaction_id is not None:
        stmt = stmt.where(RsGeDocumentLink.transaction_id == transaction_id)
    if doc_kind in ("invoice", "waybill"):
        stmt = stmt.where(RsGeDocumentLink.doc_kind == doc_kind)
    stmt = stmt.order_by(RsGeDocumentLink.doc_date.desc().nulls_last(), RsGeDocumentLink.created_at.desc()).limit(100)
    rows = (await db.scalars(stmt)).all()
    return [_serialize_doc_link(d) for d in rows]


# --- 6. Inspect & Phase 2 HITL Write Actions (Confirm / Reject / Draft Invoice / SMS 2FA) ---


async def inspect_invoice(
    db: AsyncSession, user: User, inv_id: int, *, client_override: RsGeClient | None = None
) -> dict[str, Any]:
    client = client_override or (await build_client_for_user(db, user))[0]
    header = await client.get_invoice(inv_id)
    desc_raw = await client.get_invoice_desc(inv_id)
    items = []
    for r in extract_rows(desc_raw):
        items.append(
            {
                "id": str(_pick(r, "ID") or ""),
                "goods": sanitize_untrusted_field(str(_pick(r, "GOODS", "NAME") or ""), max_chars=200),
                "unit": sanitize_untrusted_field(str(_pick(r, "G_UNIT", "UNIT") or ""), max_chars=40),
                "quantity": str(_pick(r, "G_NUMBER", "QUANTITY") or "1"),
                "full_amount_gel": f"{_to_decimal(_pick(r, 'FULL_AMOUNT', 'AMOUNT')):.2f}",
                "vat_amount_gel": f"{_to_decimal(_pick(r, 'DRG_AMOUNT', 'VAT')):.2f}",
            }
        )
    return {"invoice_id": inv_id, "header": header, "items": items}


async def inspect_waybill(
    db: AsyncSession, user: User, waybill_id: int, *, client_override: RsGeClient | None = None
) -> dict[str, Any]:
    client = client_override or (await build_client_for_user(db, user))[0]
    raw = await client.get_waybill(waybill_id)
    goods: list[dict[str, Any]] = []
    if isinstance(raw, dict):
        g_raw = raw.get("GOODS_LIST") or raw.get("WAYBILL", {}).get("GOODS_LIST")
        for r in extract_rows(g_raw):
            goods.append(
                {
                    "name": sanitize_untrusted_field(str(_pick(r, "W_NAME", "NAME") or ""), max_chars=200),
                    "quantity": str(_pick(r, "QUANTITY") or "1"),
                    "price_gel": f"{_to_decimal(_pick(r, 'PRICE')):.2f}",
                    "amount_gel": f"{_to_decimal(_pick(r, 'AMOUNT')):.2f}",
                    "unit": sanitize_untrusted_field(str(_pick(r, "UNIT_TXT", "UNIT_ID") or ""), max_chars=40),
                }
            )
    return {"waybill_id": waybill_id, "raw": raw, "goods": goods}


async def confirm_rs_invoice(
    db: AsyncSession,
    user: User,
    inv_id: int,
    *,
    status_code: int = 2,
    client_override: RsGeClient | None = None,
) -> dict[str, Any]:
    client = client_override or (await build_client_for_user(db, user))[0]
    res = await client.accept_invoice_status(inv_id, status=status_code)
    # Mark synced local doc as no longer needing action
    local_doc = await db.scalar(
        select(RsGeDocumentLink).where(
            RsGeDocumentLink.user_id == user.id,
            RsGeDocumentLink.doc_kind == "invoice",
            RsGeDocumentLink.rs_doc_id == str(inv_id),
        )
    )
    if local_doc is not None:
        local_doc.status_code = str(status_code)
        local_doc.status_label = INVOICE_STATUS_LABELS.get(str(status_code), "Confirmed")
        local_doc.needs_action = False
    db.add(
        AuditLog(
            user_id=user.id,
            action="rs_ge.invoice_confirmed",
            resource_type="rs_ge_invoice",
            resource_id=str(inv_id),
            details={"inv_id": inv_id, "status_code": status_code},
        )
    )
    await db.commit()
    return {"ok": True, "invoice_id": inv_id, "action": "confirmed", "rs_result": res}


async def reject_rs_invoice(
    db: AsyncSession,
    user: User,
    inv_id: int,
    *,
    reason: str,
    client_override: RsGeClient | None = None,
) -> dict[str, Any]:
    clean_reason = sanitize_untrusted_field(reason, max_chars=240) or "Rejected via Financinio"
    client = client_override or (await build_client_for_user(db, user))[0]
    res = await client.reject_invoice_status(inv_id, ref_text=clean_reason)
    local_doc = await db.scalar(
        select(RsGeDocumentLink).where(
            RsGeDocumentLink.user_id == user.id,
            RsGeDocumentLink.doc_kind == "invoice",
            RsGeDocumentLink.rs_doc_id == str(inv_id),
        )
    )
    if local_doc is not None:
        local_doc.needs_action = False
        local_doc.status_label = "Rejected"
    db.add(
        AuditLog(
            user_id=user.id,
            action="rs_ge.invoice_rejected",
            resource_type="rs_ge_invoice",
            resource_id=str(inv_id),
            details={"inv_id": inv_id, "reason": clean_reason},
        )
    )
    await db.commit()
    return {"ok": True, "invoice_id": inv_id, "action": "rejected", "reason": clean_reason, "rs_result": res}


async def confirm_rs_waybill(
    db: AsyncSession,
    user: User,
    waybill_id: int,
    *,
    client_override: RsGeClient | None = None,
) -> dict[str, Any]:
    client = client_override or (await build_client_for_user(db, user))[0]
    res = await client.confirm_waybill(waybill_id)
    local_doc = await db.scalar(
        select(RsGeDocumentLink).where(
            RsGeDocumentLink.user_id == user.id,
            RsGeDocumentLink.doc_kind == "waybill",
            RsGeDocumentLink.rs_doc_id == str(waybill_id),
        )
    )
    if local_doc is not None:
        local_doc.needs_action = False
        local_doc.status_label = "Confirmed"
    db.add(
        AuditLog(
            user_id=user.id,
            action="rs_ge.waybill_confirmed",
            resource_type="rs_ge_waybill",
            resource_id=str(waybill_id),
            details={"waybill_id": waybill_id},
        )
    )
    await db.commit()
    return {"ok": True, "waybill_id": waybill_id, "action": "confirmed", "rs_result": res}


async def reject_rs_waybill(
    db: AsyncSession,
    user: User,
    waybill_id: int,
    *,
    client_override: RsGeClient | None = None,
) -> dict[str, Any]:
    client = client_override or (await build_client_for_user(db, user))[0]
    res = await client.reject_waybill(waybill_id)
    local_doc = await db.scalar(
        select(RsGeDocumentLink).where(
            RsGeDocumentLink.user_id == user.id,
            RsGeDocumentLink.doc_kind == "waybill",
            RsGeDocumentLink.rs_doc_id == str(waybill_id),
        )
    )
    if local_doc is not None:
        local_doc.needs_action = False
        local_doc.status_label = "Rejected"
    db.add(
        AuditLog(
            user_id=user.id,
            action="rs_ge.waybill_rejected",
            resource_type="rs_ge_waybill",
            resource_id=str(waybill_id),
            details={"waybill_id": waybill_id},
        )
    )
    await db.commit()
    return {"ok": True, "waybill_id": waybill_id, "action": "rejected", "rs_result": res}


async def draft_rs_invoice(
    db: AsyncSession,
    user: User,
    *,
    buyer_tin: str,
    operation_date: str,
    goods_name: str,
    quantity: float = 1.0,
    unit: str = "service",
    full_amount_gel: float,
    vat_mode: str = "non_taxable",  # non_taxable (-1) | zero (0) | standard_18
    note: str = "",
    client_override: RsGeClient | None = None,
) -> dict[str, Any]:
    """Create a DRAFT NTOS tax invoice on RS.ge (status=0 saved, never auto-sent)."""
    if client_override is not None:
        conn = await get_rs_connection(db, user)
        if conn is None:
            raise ValueError("RS.ge is not connected.")
        client = client_override
    else:
        client, conn = await build_client_for_user(db, user)

    seller_un_id = conn.un_id
    if not seller_un_id:
        raise ValueError("Your RS.ge NTOS `un_id` is not resolved. Enter your e-declaration User ID in RS.ge Connect.")

    clean_buyer_tin = re.sub(r"\D", "", buyer_tin.strip())
    buyer_un_raw = await client.get_un_id_from_tin(clean_buyer_tin)
    buyer_un_id = _to_int(
        _pick(buyer_un_raw, "get_un_id_from_tinResult", "un_id")
        if isinstance(buyer_un_raw, dict)
        else buyer_un_raw,
        0,
    )
    if buyer_un_id <= 0:
        raise ValueError(f"Could not find NTOS taxpayer unique ID for buyer TIN {clean_buyer_tin}.")

    op_dt = operation_date if "T" in operation_date else f"{operation_date}T00:00:00"
    save_res = await client.save_invoice_n(
        invois_id=0,
        operation_date=op_dt,
        seller_un_id=seller_un_id,
        buyer_un_id=buyer_un_id,
        note=sanitize_untrusted_field(note, max_chars=240),
    )

    new_inv_id = _to_int(
        _pick(save_res, "invois_id", "save_invoice_nResult", "ID")
        if isinstance(save_res, dict)
        else save_res,
        0,
    )

    if vat_mode == "standard_18":
        drg_amt = round(full_amount_gel * 18.0 / 118.0, 2)
    elif vat_mode == "zero":
        drg_amt = 0.0
    else:
        drg_amt = -1.0

    desc_res = None
    if new_inv_id > 0:
        desc_res = await client.save_invoice_desc(
            invois_id=new_inv_id,
            goods=sanitize_untrusted_field(goods_name, max_chars=180),
            g_unit=sanitize_untrusted_field(unit, max_chars=40) or "service",
            g_number=quantity,
            full_amount=full_amount_gel,
            drg_amount=drg_amt,
        )

    db.add(
        AuditLog(
            user_id=user.id,
            action="rs_ge.invoice_drafted",
            resource_type="rs_ge_invoice",
            resource_id=str(new_inv_id or 0),
            details={
                "buyer_tin": clean_buyer_tin,
                "buyer_un_id": buyer_un_id,
                "full_amount_gel": full_amount_gel,
                "vat_mode": vat_mode,
            },
        )
    )
    await db.commit()
    return {
        "ok": new_inv_id > 0,
        "invoice_id": new_inv_id,
        "buyer_tin": clean_buyer_tin,
        "buyer_un_id": buyer_un_id,
        "full_amount_gel": f"{full_amount_gel:.2f}",
        "status": "saved_draft",
        "save_result": save_res,
        "line_item_result": desc_res,
    }


async def sms_request_activation(
    db: AsyncSession, user: User, *, client_override: RsGeClient | None = None
) -> dict[str, Any]:
    if client_override is not None:
        conn = await get_rs_connection(db, user)
        if conn is None:
            raise ValueError("RS.ge is not connected.")
        client = client_override
    else:
        client, conn = await build_client_for_user(db, user)
    res = await client.payer_info_activation(conn.tin, status=1)
    return {"ok": True, "tin": conn.tin, "rs_result": res}


async def sms_verify_code(
    db: AsyncSession, user: User, sms_code: str, *, client_override: RsGeClient | None = None
) -> dict[str, Any]:
    if client_override is not None:
        conn = await get_rs_connection(db, user)
        if conn is None:
            raise ValueError("RS.ge is not connected.")
        client = client_override
    else:
        client, conn = await build_client_for_user(db, user)
    res = await client.tp_sms_verification(conn.tin, sms_code.strip())
    conn.sms_2fa_activated = True
    await db.commit()
    return {"ok": True, "tin": conn.tin, "sms_2fa_activated": True, "rs_result": res}
