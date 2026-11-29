"""Unified Live Notification Center & Instant Resend Trigger Alert Engine."""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.accounting import ClientInvoice
from app.models.base import utcnow
from app.models.finance import Transaction
from app.models.ingestion import UploadedDocument
from app.models.markets import MarketWatchlistItem
from app.models.notifications import UserNotification
from app.models.planning import RecurringItem
from app.models.rs_ge import RsGeConnection
from app.models.tax import TaxIncomeEntry
from app.models.user import User
from app.services.email_service import _esc, _wrap_email_shell, send_via_resend
from app.services.market_data_service import fetch_multiple_charts
from app.services.planning_service import get_budget_overview

logger = logging.getLogger(__name__)


def _build_instant_alert_email_html(
    *,
    user: User,
    alerts: list[UserNotification],
) -> tuple[str, str]:
    settings = get_settings()
    base = settings.frontend_url.rstrip("/")
    first_name = (user.full_name or "there").split()[0]

    severity_badge = {
        "alert": ("#fb7185", "rgba(244,63,94,0.14)", "URGENT"),
        "warning": ("#fbbf24", "rgba(245,158,11,0.14)", "WATCH"),
        "success": ("#34d399", "rgba(16,185,129,0.14)", "TARGET HIT"),
        "info": ("#38bdf8", "rgba(14,165,233,0.14)", "NOTICE"),
    }

    cards_html = []
    for n in alerts[:8]:
        color, bg, tag = severity_badge.get(n.severity, severity_badge["info"])
        cta = f"{base}{n.action_url}" if n.action_url and n.action_url.startswith("/") else base
        cards_html.append(
            f"""<div style="margin-bottom:12px;padding:14px 16px;background-color:#020617;border:1px solid #1e293b;border-left:3px solid {color};border-radius:12px;">
              <div style="margin-bottom:6px;">
                <span style="display:inline-block;padding:2px 8px;border-radius:999px;background-color:{bg};color:{color};font-size:10px;font-weight:800;letter-spacing:0.06em;">{tag}</span>
              </div>
              <div style="font-size:14px;font-weight:700;color:#ffffff;margin-bottom:4px;">{_esc(n.title)}</div>
              <div style="font-size:13px;color:#cbd5e1;line-height:1.5;margin-bottom:8px;">{_esc(n.body)}</div>
              <a href="{cta}" style="font-size:12px;color:#34d399;text-decoration:none;font-weight:700;">Review in Financinio →</a>
            </div>"""
        )

    body_html = f"""
      <p style="margin:0 0 16px 0;font-size:14px;color:#cbd5e1;line-height:1.6;">
        Hi <strong style="color:#ffffff;">{_esc(first_name)}</strong> — Luna detected <strong style="color:#ffffff;">{len(alerts)}</strong> financial alert{"s" if len(alerts) != 1 else ""} requiring your attention.
      </p>
      {"".join(cards_html)}
      <div style="margin-top:20px;text-align:center;">
        <a href="{base}/" style="display:inline-block;padding:12px 24px;background-color:#10b981;color:#020617;font-size:13px;font-weight:800;text-decoration:none;border-radius:11px;">
          Open Financinio Command Center →
        </a>
      </div>
    """

    top_title = alerts[0].title if alerts else "Financinio Alert"
    subject = (
        f"Luna Alert: {top_title}"
        if len(alerts) == 1
        else f"Luna Alert ({len(alerts)} triggers): {top_title}"
    )
    html_body = _wrap_email_shell(
        badge="Luna Instant Alert",
        title=f"{len(alerts)} Live Financial Trigger{'s' if len(alerts) != 1 else ''}",
        subtitle="Real-time watch on your markets targets, budgets, bills, warranties & anomalies",
        preheader=top_title,
        body_html=body_html,
        frontend_url=settings.frontend_url,
    )
    return subject, html_body


async def evaluate_user_alerts(
    db: AsyncSession,
    user: User,
    *,
    send_emails: bool = False,
    check_markets: bool = True,
) -> dict[str, Any]:
    """Evaluate all 5 live alert engines for `user`, create deduplicated notifications, and optionally email."""
    today = date.today()
    month_tag = today.strftime("%Y-%m")
    day_tag = today.isoformat()

    existing_keys = set(
        (
            await db.scalars(
                select(UserNotification.dedupe_key).where(
                    UserNotification.user_id == user.id,
                    UserNotification.dedupe_key.is_not(None),
                )
            )
        ).all()
    )

    created: list[UserNotification] = []

    def _queue(
        *,
        dedupe_key: str,
        kind: str,
        severity: str,
        title: str,
        body: str,
        action_url: str,
        data: dict[str, Any] | None = None,
    ) -> None:
        if dedupe_key in existing_keys:
            return
        existing_keys.add(dedupe_key)
        notif = UserNotification(
            user_id=user.id,
            kind=kind,
            severity=severity,
            title=title[:180],
            body=body,
            action_url=action_url,
            dedupe_key=dedupe_key[:120],
            is_read=False,
            data=data or {},
        )
        db.add(notif)
        created.append(notif)

    # 1. Markets Watchlist Price Targets
    if check_markets:
        wl_items = (
            await db.scalars(
                select(MarketWatchlistItem).where(
                    MarketWatchlistItem.user_id == user.id,
                    MarketWatchlistItem.alert_enabled.is_(True),
                )
            )
        ).all()
        target_items = [
            w for w in wl_items if w.target_buy_price is not None or w.target_sell_price is not None
        ]
        if target_items:
            charts = await fetch_multiple_charts([w.symbol for w in target_items], range_str="1mo")
            for w in target_items:
                ch = charts.get(w.symbol)
                if ch is None or ch.price <= 0:
                    continue
                live_p = Decimal(str(ch.price))
                if w.target_buy_price is not None and live_p <= w.target_buy_price:
                    _queue(
                        dedupe_key=f"price_buy:{w.symbol}:{day_tag}",
                        kind="price_alert",
                        severity="success",
                        title=f"{w.symbol} hit Buy Target ({ch.currency} {live_p:.2f})",
                        body=(
                            f"{w.display_name} ({w.symbol}) is trading at {ch.currency} {live_p:.2f}, "
                            f"at or below your buy target of {w.target_buy_price:.2f}."
                        ),
                        action_url="/markets",
                        data={"symbol": w.symbol, "price": float(live_p), "target_buy": float(w.target_buy_price), "notify_email": w.notify_email},
                    )
                    w.last_alert_triggered_at = utcnow()
                if w.target_sell_price is not None and live_p >= w.target_sell_price:
                    _queue(
                        dedupe_key=f"price_sell:{w.symbol}:{day_tag}",
                        kind="price_alert",
                        severity="success",
                        title=f"{w.symbol} hit Sell Target ({ch.currency} {live_p:.2f})",
                        body=(
                            f"{w.display_name} ({w.symbol}) reached {ch.currency} {live_p:.2f}, "
                            f"crossing your sell target of {w.target_sell_price:.2f}."
                        ),
                        action_url="/markets",
                        data={"symbol": w.symbol, "price": float(live_p), "target_sell": float(w.target_sell_price), "notify_email": w.notify_email},
                    )
                    w.last_alert_triggered_at = utcnow()

    # 2. Budget Threshold & Overrun Alerts (80% warning / 100% overrun)
    budgets = await get_budget_overview(db, user)
    for b in budgets.budgets:
        if not b.is_active:
            continue
        if b.status == "over_budget":
            _queue(
                dedupe_key=f"budget_over:{b.id}:{month_tag}",
                kind="budget_alert",
                severity="alert",
                title=f"{b.category_name} is over budget ({b.percent_used:.0f}%)",
                body=(
                    f"Spent {user.base_currency} {b.spent:.2f} against your "
                    f"{user.base_currency} {b.effective_limit:.2f} monthly limit."
                ),
                action_url="/budgets",
                data={"budget_id": str(b.id), "category": b.category_name, "percent_used": b.percent_used},
            )
        elif b.status == "warning":
            _queue(
                dedupe_key=f"budget_warn:{b.id}:{month_tag}",
                kind="budget_alert",
                severity="warning",
                title=f"{b.category_name} reached {b.percent_used:.0f}% of budget",
                body=(
                    f"You have {user.base_currency} {b.remaining:.2f} remaining in {b.category_name} "
                    f"with {budgets.days_in_month - budgets.days_elapsed} days left this month."
                ),
                action_url="/budgets",
                data={"budget_id": str(b.id), "category": b.category_name, "percent_used": b.percent_used},
            )

    # 3. Bills Due Soon (<= 3 days)
    soon = today + timedelta(days=3)
    due_items = (
        await db.scalars(
            select(RecurringItem).where(
                RecurringItem.user_id == user.id,
                RecurringItem.is_active.is_(True),
                RecurringItem.direction == "outflow",
                RecurringItem.next_due_date <= soon,
            )
        )
    ).all()
    for r in due_items:
        days_left = (r.next_due_date - today).days
        when = "overdue" if days_left < 0 else ("due today" if days_left == 0 else f"due in {days_left}d")
        _queue(
            dedupe_key=f"bill_due:{r.id}:{r.next_due_date.isoformat()}",
            kind="bill_due",
            severity="alert" if days_left <= 0 else "warning",
            title=f"Bill {when}: {r.merchant_name} ({r.currency} {r.amount:.2f})",
            body=f"{r.merchant_name} ({r.cadence}) is scheduled for {r.next_due_date.isoformat()}.",
            action_url="/recurring",
            data={"recurring_id": str(r.id), "due_date": r.next_due_date.isoformat()},
        )

    # 4. Warranty & Return Window Expiring (<= 7 days)
    week_out = today + timedelta(days=7)
    vault_docs = (
        await db.scalars(
            select(UploadedDocument).where(UploadedDocument.user_id == user.id)
        )
    ).all()
    for doc in vault_docs:
        label = doc.merchant_name or doc.filename
        if doc.return_by_date and today <= doc.return_by_date <= week_out:
            dleft = (doc.return_by_date - today).days
            _queue(
                dedupe_key=f"return_exp:{doc.id}:{doc.return_by_date.isoformat()}",
                kind="warranty_expiring",
                severity="warning",
                title=f"Return window ends in {dleft}d: {label}",
                body=f"Your receipt '{doc.filename}' has a return deadline on {doc.return_by_date.isoformat()}.",
                action_url="/imports",
                data={"document_id": str(doc.id), "return_by_date": doc.return_by_date.isoformat()},
            )
        if doc.warranty_expires_at and today <= doc.warranty_expires_at <= week_out:
            dleft = (doc.warranty_expires_at - today).days
            _queue(
                dedupe_key=f"warranty_exp:{doc.id}:{doc.warranty_expires_at.isoformat()}",
                kind="warranty_expiring",
                severity="info",
                title=f"Warranty expires in {dleft}d: {label}",
                body=f"Warranty recorded on '{doc.filename}' expires on {doc.warranty_expires_at.isoformat()}.",
                action_url="/imports",
                data={"document_id": str(doc.id), "warranty_expires_at": doc.warranty_expires_at.isoformat()},
            )

    # 5. Duplicate Charge Anomaly (same merchant + exact amount within 48h in last 14d)
    cutoff_14d = today - timedelta(days=14)
    recent_txs = (
        await db.scalars(
            select(Transaction).where(
                Transaction.user_id == user.id,
                Transaction.direction == "outflow",
                Transaction.is_transfer.is_(False),
                Transaction.parent_transaction_id.is_(None),
                Transaction.occurred_at >= cutoff_14d,
            )
        )
    ).all()
    grouped: dict[tuple[str, Decimal], list[Transaction]] = defaultdict(list)
    for tx in recent_txs:
        grouped[(tx.merchant_clean.lower(), tx.amount)].append(tx)
    for (_m, amt), group in grouped.items():
        if len(group) >= 2:
            group.sort(key=lambda t: t.occurred_at)
            if (group[-1].occurred_at - group[-2].occurred_at).days <= 2:
                m_clean = group[-1].merchant_clean
                _queue(
                    dedupe_key=f"dup_tx:{m_clean.lower()}:{amt}:{group[-1].occurred_at.isoformat()}",
                    kind="anomaly",
                    severity="alert",
                    title=f"Possible duplicate charge: {m_clean} ({group[-1].currency} {amt:.2f})",
                    body=(
                        f"Two identical charges of {group[-1].currency} {amt:.2f} at {m_clean} "
                        f"appeared within 48 hours ({group[-2].occurred_at.isoformat()} & {group[-1].occurred_at.isoformat()})."
                    ),
                    action_url="/transactions",
                    data={"merchant": m_clean, "amount": f"{amt:.2f}"},
                )

    # 6. Georgian 1% IE Monthly RS.ge Filing Reminder (undeclared entries for prior month before 15th)
    prev_m = 12 if today.month == 1 else today.month - 1
    prev_y = today.year - 1 if today.month == 1 else today.year
    prev_start = date(prev_y, prev_m, 1)
    prev_end = date(today.year, today.month, 1) - timedelta(days=1)
    undeclared_tax = (
        await db.scalars(
            select(TaxIncomeEntry).where(
                TaxIncomeEntry.user_id == user.id,
                TaxIncomeEntry.is_declared.is_(False),
                TaxIncomeEntry.received_date >= prev_start,
                TaxIncomeEntry.received_date <= prev_end,
            )
        )
    ).all()
    if undeclared_tax and today.day <= 15:
        due_tax_gel = sum((e.tax_due_gel for e in undeclared_tax), Decimal("0.00"))
        days_left = 15 - today.day
        _queue(
            dedupe_key=f"tax_ie_due:{prev_y:04d}-{prev_m:02d}",
            kind="bill_due",
            severity="alert" if days_left <= 3 else "warning",
            title=f"RS.ge 1% IE Tax Filing Due in {days_left}d (₾{due_tax_gel:.2f})",
            body=(
                f"You have {len(undeclared_tax)} undeclared IE income receipt(s) for "
                f"{prev_start.strftime('%B %Y')} totaling ₾{due_tax_gel:.2f} in 1% tax due by the 15th."
            ),
            action_url="/tax",
            data={"period": f"{prev_y:04d}-{prev_m:02d}", "tax_due_gel": f"{due_tax_gel:.2f}"},
        )

    # 7 & 8. Live RS.ge Tax Balance / Penalty Radar & Pending Invoices/Waybills Inbox
    rs_conn = await db.scalar(
        select(RsGeConnection).where(
            RsGeConnection.user_id == user.id,
            RsGeConnection.is_connected.is_(True),
        )
    )
    if rs_conn is not None and isinstance(rs_conn.cached_snapshot, dict):
        snap = rs_conn.cached_snapshot
        unpaid_rs = Decimal(str(snap.get("unpaid_tax_gel") or "0"))
        penalties_rs = Decimal(str(snap.get("penalties_gel") or "0"))
        if unpaid_rs > 0 or penalties_rs > 0:
            total_due = (unpaid_rs + penalties_rs).quantize(Decimal("0.01"))
            _queue(
                dedupe_key=f"rs_ge_debt:{day_tag}:{total_due}",
                kind="anomaly",
                severity="alert",
                title=f"RS.ge Unpaid Tax / Penalty Alert (₾{total_due:.2f})",
                body=(
                    f"RS.ge Comparison Act shows ₾{unpaid_rs:.2f} unpaid tax balance and "
                    f"₾{penalties_rs:.2f} in accrued penalties/markups. Review immediately to avoid bank collection."
                ),
                action_url="/tax",
                data={
                    "unpaid_tax_gel": f"{unpaid_rs:.2f}",
                    "penalties_gel": f"{penalties_rs:.2f}",
                    "notify_email": True,
                },
            )
        pending_inv = int(snap.get("pending_invoices_count") or 0)
        pending_wb = int(snap.get("pending_waybills_count") or 0)
        if pending_inv > 0 or pending_wb > 0:
            parts = []
            if pending_inv > 0:
                parts.append(f"{pending_inv} invoice{'s' if pending_inv != 1 else ''}")
            if pending_wb > 0:
                parts.append(f"{pending_wb} waybill{'s' if pending_wb != 1 else ''}")
            summary_str = " & ".join(parts)
            _queue(
                dedupe_key=f"rs_ge_pending:{day_tag}:{pending_inv}:{pending_wb}",
                kind="bill_due",
                severity="warning",
                title=f"RS.ge Action Needed: {summary_str} awaiting confirmation",
                body=f"You have {summary_str} on RS.ge waiting for your review, confirmation, or rejection.",
                action_url="/tax",
                data={"pending_invoices": pending_inv, "pending_waybills": pending_wb},
            )

    # 9. Georgia 100k GEL VAT Rolling Cap + Overdue Client Invoices (AR)
    rolling_start = today - timedelta(days=365)
    domestic_12m = sum(
        (
            e.gel_amount
            for e in (
                await db.scalars(
                    select(TaxIncomeEntry).where(
                        TaxIncomeEntry.user_id == user.id,
                        TaxIncomeEntry.is_georgian_source.is_(True),
                        TaxIncomeEntry.received_date >= rolling_start,
                    )
                )
            ).all()
        ),
        Decimal("0.00"),
    )
    if domestic_12m >= Decimal("80000.00"):
        pct = round(float(domestic_12m / Decimal("100000.00") * 100), 1)
        _queue(
            dedupe_key=f"vat_100k_cap:{month_tag}:{'crit' if pct >= 95 else 'warn'}",
            kind="anomaly",
            severity="alert" if pct >= 95 else "warning",
            title=f"Georgia 100,000 ₾ VAT Cap Alert ({pct}%)",
            body=(
                f"Your rolling 12-month Georgian-source taxable turnover reached ₾{domestic_12m:,.2f}. "
                f"Mandatory RS.ge VAT registration applies within 2 business days of crossing ₾100,000."
            ),
            action_url="/tax",
            data={"domestic_12m_gel": f"{domestic_12m:.2f}", "pct": pct, "notify_email": True},
        )

    overdue_invs = (
        await db.scalars(
            select(ClientInvoice).where(
                ClientInvoice.user_id == user.id,
                ClientInvoice.status == "sent",
                ClientInvoice.due_date < today,
            )
        )
    ).all()
    for inv in overdue_invs[:3]:
        days_late = (today - inv.due_date).days
        _queue(
            dedupe_key=f"inv_overdue:{inv.id}:{month_tag}",
            kind="bill_due",
            severity="warning",
            title=f"Overdue Client Invoice {inv.invoice_number} ({inv.currency} {inv.total_amount:.2f})",
            body=f"{inv.client_name} is {days_late} day(s) past due (due {inv.due_date.isoformat()}).",
            action_url="/tax",
            data={"invoice_id": str(inv.id), "days_late": days_late},
        )

    if created:
        await db.commit()
        for n in created:
            await db.refresh(n)

    emailed_count = 0
    email_error: str | None = None
    if send_emails and created and user.email_instant_alerts:
        emailable = []
        for n in created:
            if n.kind == "price_alert" and (
                not user.email_price_alerts or n.data.get("notify_email") is False
            ):
                continue
            if n.kind == "budget_alert" and not user.email_budget_alerts:
                continue
            emailable.append(n)

        if emailable:
            try:
                subject, html_body = _build_instant_alert_email_html(user=user, alerts=emailable)
                await send_via_resend(to_email=user.email, subject=subject, html_body=html_body)
                now = utcnow()
                for n in emailable:
                    n.emailed_at = now
                await db.commit()
                emailed_count = len(emailable)
            except Exception as exc:
                email_error = str(exc)
                logger.warning("Instant alert email skipped/failed for %s: %s", user.email, exc)

    return {
        "created_count": len(created),
        "emailed_count": emailed_count,
        "email_error": email_error,
        "created_ids": [str(n.id) for n in created],
    }
