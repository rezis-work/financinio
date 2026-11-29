"""Unified Live Notification Center & Instant Resend Trigger Alert API."""

from __future__ import annotations

import secrets
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.database import get_db
from app.models.notifications import UserNotification
from app.models.user import User
from app.services.notification_service import evaluate_user_alerts

router = APIRouter(prefix="/notifications", tags=["Notification Center & Live Alerts"])


class NotificationPrefsUpdate(BaseModel):
    email_instant_alerts: bool | None = None
    email_price_alerts: bool | None = None
    email_budget_alerts: bool | None = None


def _notif_to_dict(n: UserNotification) -> dict:
    return {
        "id": str(n.id),
        "kind": n.kind,
        "severity": n.severity,
        "title": n.title,
        "body": n.body,
        "action_url": n.action_url,
        "is_read": n.is_read,
        "emailed_at": n.emailed_at.isoformat() if n.emailed_at else None,
        "data": n.data or {},
        "created_at": n.created_at.isoformat(),
    }


@router.get("")
async def list_notifications(
    unread_only: bool = Query(default=False),
    limit: int = Query(default=40, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    filters = [UserNotification.user_id == current_user.id]
    if unread_only:
        filters.append(UserNotification.is_read.is_(False))

    rows = (
        await db.scalars(
            select(UserNotification)
            .where(*filters)
            .order_by(UserNotification.is_read.asc(), UserNotification.created_at.desc())
            .limit(limit)
        )
    ).all()

    unread_count = (
        await db.scalar(
            select(func.count(UserNotification.id)).where(
                UserNotification.user_id == current_user.id,
                UserNotification.is_read.is_(False),
            )
        )
        or 0
    )

    return {
        "unread_count": unread_count,
        "preferences": {
            "email_instant_alerts": current_user.email_instant_alerts,
            "email_price_alerts": current_user.email_price_alerts,
            "email_budget_alerts": current_user.email_budget_alerts,
        },
        "items": [_notif_to_dict(n) for n in rows],
    }


@router.post("/evaluate")
async def trigger_alert_evaluation(
    send_email: bool = Query(default=False),
    check_markets: bool = Query(default=True),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Evaluate price targets, budget thresholds, bills due, warranties & duplicate charges now."""
    summary = await evaluate_user_alerts(
        db,
        current_user,
        send_emails=send_email,
        check_markets=check_markets,
    )
    unread_count = (
        await db.scalar(
            select(func.count(UserNotification.id)).where(
                UserNotification.user_id == current_user.id,
                UserNotification.is_read.is_(False),
            )
        )
        or 0
    )
    return {**summary, "unread_count": unread_count}


@router.patch("/{notification_id}/read")
async def mark_notification_read(
    notification_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    notif = await db.scalar(
        select(UserNotification).where(
            UserNotification.id == notification_id,
            UserNotification.user_id == current_user.id,
        )
    )
    if notif is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found.")
    notif.is_read = True
    await db.commit()
    await db.refresh(notif)
    return _notif_to_dict(notif)


@router.post("/read-all")
async def mark_all_notifications_read(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await db.execute(
        update(UserNotification)
        .where(UserNotification.user_id == current_user.id, UserNotification.is_read.is_(False))
        .values(is_read=True)
    )
    await db.commit()
    return {"status": "ok"}


@router.delete("/{notification_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_notification(
    notification_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    notif = await db.scalar(
        select(UserNotification).where(
            UserNotification.id == notification_id,
            UserNotification.user_id == current_user.id,
        )
    )
    if notif is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found.")
    await db.delete(notif)
    await db.commit()


@router.patch("/preferences")
async def update_notification_preferences(
    payload: NotificationPrefsUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if payload.email_instant_alerts is not None:
        current_user.email_instant_alerts = payload.email_instant_alerts
    if payload.email_price_alerts is not None:
        current_user.email_price_alerts = payload.email_price_alerts
    if payload.email_budget_alerts is not None:
        current_user.email_budget_alerts = payload.email_budget_alerts
    await db.commit()
    await db.refresh(current_user)
    return {
        "email_instant_alerts": current_user.email_instant_alerts,
        "email_price_alerts": current_user.email_price_alerts,
        "email_budget_alerts": current_user.email_budget_alerts,
    }


@router.post("/cron/dispatch-alerts")
async def cron_dispatch_alerts(
    x_cron_secret: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Scheduled cron endpoint (X-Cron-Secret protected) to evaluate alerts & email triggers."""
    settings = get_settings()
    if not settings.cron_secret or not x_cron_secret or not secrets.compare_digest(
        x_cron_secret, settings.cron_secret
    ):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid cron secret.")

    users = (
        await db.scalars(select(User).where(User.is_active.is_(True)))
    ).all()
    total_created = 0
    total_emailed = 0
    for u in users:
        res = await evaluate_user_alerts(db, u, send_emails=True, check_markets=True)
        total_created += res["created_count"]
        total_emailed += res["emailed_count"]

    return {
        "users_checked": len(users),
        "alerts_created": total_created,
        "emails_sent": total_emailed,
    }
