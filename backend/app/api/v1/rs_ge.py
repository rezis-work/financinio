"""Georgia Revenue Service (rs.ge) Live Portal, Reconciliation, Inbox & TIN Lookup API."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.finance import Transaction
from app.models.rs_ge import RsGeDocumentLink
from app.models.user import User
from app.services.rs_ge_client import RsGeSoapError
from app.services.rs_ge_service import (
    confirm_rs_invoice,
    confirm_rs_waybill,
    connect_rs_ge,
    disconnect_rs_ge,
    draft_rs_invoice,
    get_rs_connection,
    get_rs_ge_overview,
    inspect_invoice,
    inspect_waybill,
    list_rs_documents,
    lookup_tin,
    reject_rs_invoice,
    reject_rs_waybill,
    serialize_connection_status,
    sms_request_activation,
    sms_verify_code,
    sync_and_match_rs_documents,
)

router = APIRouter(prefix="/rs-ge", tags=["Georgia RS.ge Live Portal"])


class RsGeConnectRequest(BaseModel):
    su: str = Field(min_length=4, max_length=120, description="Service username in `username:TIN` format")
    sp: str = Field(min_length=1, max_length=120, description="Service password")
    rs_user_id: int = Field(default=0, ge=0, description="Optional e-declaration numeric User ID for NTOS invoices")


class RejectInvoiceRequest(BaseModel):
    reason: str = Field(min_length=2, max_length=240)


class DraftInvoiceRequest(BaseModel):
    buyer_tin: str = Field(min_length=6, max_length=20)
    operation_date: str = Field(min_length=10, max_length=24)
    goods_name: str = Field(min_length=2, max_length=180)
    quantity: float = Field(default=1.0, gt=0)
    unit: str = Field(default="service", max_length=40)
    full_amount_gel: float = Field(gt=0, le=10_000_000)
    vat_mode: str = Field(default="non_taxable")  # non_taxable | zero | standard_18
    note: str = Field(default="", max_length=240)


class LinkTransactionRequest(BaseModel):
    transaction_id: UUID | None = None


class SmsVerifyRequest(BaseModel):
    sms_code: str = Field(min_length=3, max_length=16)


def _handle_rs_error(exc: Exception) -> HTTPException:
    if isinstance(exc, ValueError):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    if isinstance(exc, RsGeSoapError):
        return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))
    return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="RS.ge request failed.")


@router.get("/status")
async def get_rs_status(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    conn = await get_rs_connection(db, current_user)
    return serialize_connection_status(conn)


@router.post("/connect")
async def connect_rs_account(
    payload: RsGeConnectRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await connect_rs_ge(
            db,
            current_user,
            su=payload.su,
            sp=payload.sp,
            rs_user_id=payload.rs_user_id,
        )
    except Exception as exc:
        raise _handle_rs_error(exc) from exc


@router.delete("/disconnect")
async def disconnect_rs_account(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await disconnect_rs_ge(db, current_user)


@router.get("/overview")
async def get_rs_overview(
    year: int | None = Query(default=None, ge=2020, le=2035),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await get_rs_ge_overview(db, current_user, year=year)
    except Exception as exc:
        raise _handle_rs_error(exc) from exc


@router.get("/lookup-tin")
async def lookup_rs_tin(
    tin: str = Query(min_length=6, max_length=20),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await lookup_tin(db, current_user, tin)
    except Exception as exc:
        raise _handle_rs_error(exc) from exc


@router.post("/sync-documents")
async def sync_rs_documents(
    days: int = Query(default=90, ge=7, le=365),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await sync_and_match_rs_documents(db, current_user, days=days)
    except Exception as exc:
        raise _handle_rs_error(exc) from exc


@router.get("/documents")
async def get_synced_rs_documents(
    doc_kind: str | None = Query(default=None),
    transaction_id: UUID | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    docs = await list_rs_documents(db, current_user, transaction_id=transaction_id, doc_kind=doc_kind)
    return {"items": docs, "count": len(docs)}


@router.patch("/documents/{doc_id}/link")
async def link_rs_document_to_transaction(
    doc_id: UUID,
    payload: LinkTransactionRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    doc = await db.scalar(
        select(RsGeDocumentLink).where(
            RsGeDocumentLink.id == doc_id, RsGeDocumentLink.user_id == current_user.id
        )
    )
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="RS.ge document not found.")
    if payload.transaction_id is not None:
        tx = await db.scalar(
            select(Transaction).where(
                Transaction.id == payload.transaction_id, Transaction.user_id == current_user.id
            )
        )
        if tx is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found.")
    doc.transaction_id = payload.transaction_id
    await db.commit()
    return {"ok": True, "id": str(doc.id), "transaction_id": str(doc.transaction_id) if doc.transaction_id else None}


@router.get("/invoices/{inv_id}")
async def get_rs_invoice_detail(
    inv_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await inspect_invoice(db, current_user, inv_id)
    except Exception as exc:
        raise _handle_rs_error(exc) from exc


@router.post("/invoices/draft", status_code=status.HTTP_201_CREATED)
async def create_rs_draft_invoice(
    payload: DraftInvoiceRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await draft_rs_invoice(
            db,
            current_user,
            buyer_tin=payload.buyer_tin,
            operation_date=payload.operation_date,
            goods_name=payload.goods_name,
            quantity=payload.quantity,
            unit=payload.unit,
            full_amount_gel=payload.full_amount_gel,
            vat_mode=payload.vat_mode,
            note=payload.note,
        )
    except Exception as exc:
        raise _handle_rs_error(exc) from exc


@router.post("/invoices/{inv_id}/confirm")
async def confirm_invoice_endpoint(
    inv_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await confirm_rs_invoice(db, current_user, inv_id)
    except Exception as exc:
        raise _handle_rs_error(exc) from exc


@router.post("/invoices/{inv_id}/reject")
async def reject_invoice_endpoint(
    inv_id: int,
    payload: RejectInvoiceRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await reject_rs_invoice(db, current_user, inv_id, reason=payload.reason)
    except Exception as exc:
        raise _handle_rs_error(exc) from exc


@router.get("/waybills/{waybill_id}")
async def get_rs_waybill_detail(
    waybill_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await inspect_waybill(db, current_user, waybill_id)
    except Exception as exc:
        raise _handle_rs_error(exc) from exc


@router.post("/waybills/{waybill_id}/confirm")
async def confirm_waybill_endpoint(
    waybill_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await confirm_rs_waybill(db, current_user, waybill_id)
    except Exception as exc:
        raise _handle_rs_error(exc) from exc


@router.post("/waybills/{waybill_id}/reject")
async def reject_waybill_endpoint(
    waybill_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await reject_rs_waybill(db, current_user, waybill_id)
    except Exception as exc:
        raise _handle_rs_error(exc) from exc


@router.post("/sms/request")
async def request_rs_sms_2fa(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await sms_request_activation(db, current_user)
    except Exception as exc:
        raise _handle_rs_error(exc) from exc


@router.post("/sms/verify")
async def verify_rs_sms_2fa(
    payload: SmsVerifyRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await sms_verify_code(db, current_user, payload.sms_code)
    except Exception as exc:
        raise _handle_rs_error(exc) from exc
