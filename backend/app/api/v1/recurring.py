from datetime import date
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.finance import Account, Transaction
from app.models.planning import RecurringItem
from app.models.user import User
from app.schemas.planning import (
    DetectRecurringResponse,
    RecurringCreate,
    RecurringItemResponse,
    RecurringOverviewResponse,
    RecurringUpdate,
)
from app.services.fx_service import get_fx_rate
from app.services.ledger_service import (
    compute_transaction_fingerprint,
    normalize_merchant_name,
    recalculate_account_balance,
)
from app.services.planning_service import (
    _recurring_to_response,
    advance_recurring_due_date,
    detect_recurring_from_ledger,
    get_cashflow_calendar,
    get_recurring_overview,
)

router = APIRouter(prefix="/recurring", tags=["Recurring & Subscriptions"])


@router.get("", response_model=RecurringOverviewResponse)
async def list_recurring(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RecurringOverviewResponse:
    return await get_recurring_overview(db, current_user)


@router.get("/calendar")
async def cashflow_calendar(
    days: int = Query(default=30, ge=7, le=60),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """30-Day projected cash flow calendar & low-balance radar."""
    return await get_cashflow_calendar(db, current_user, days=days)


@router.post("/{item_id}/mark-paid")
async def mark_recurring_paid(
    item_id: UUID,
    account_id: UUID | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Log this recurring bill/income as a real transaction and advance next_due_date by one cadence."""
    item = await db.scalar(
        select(RecurringItem).where(
            RecurringItem.id == item_id, RecurringItem.user_id == current_user.id
        )
    )
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Recurring item not found."
        )

    target_acc_id = account_id or item.account_id
    acc: Account | None = None
    if target_acc_id is not None:
        acc = await db.scalar(
            select(Account).where(Account.id == target_acc_id, Account.user_id == current_user.id)
        )
    if acc is None:
        acc = await db.scalar(
            select(Account)
            .where(Account.user_id == current_user.id, Account.is_archived.is_(False))
            .order_by(Account.created_at.asc())
            .limit(1)
        )

    tx_id: str | None = None
    if acc is not None:
        today = date.today()
        rate = await get_fx_rate(item.currency, current_user.base_currency)
        base_amt = (item.amount * rate).quantize(Decimal("0.01"))
        fp = compute_transaction_fingerprint(
            account_id=acc.id,
            occurred_at=today,
            amount=item.amount,
            direction=item.direction,
            merchant_raw=item.merchant_name,
        )
        tx = Transaction(
            user_id=current_user.id,
            account_id=acc.id,
            category_id=item.category_id,
            amount=item.amount,
            currency=item.currency,
            base_amount=base_amt,
            fx_rate=rate,
            direction=item.direction,
            occurred_at=today,
            merchant_raw=item.merchant_name,
            merchant_clean=normalize_merchant_name(item.merchant_name),
            description=f"Recurring {item.cadence} payment",
            tags=["recurring"],
            fingerprint=fp,
        )
        db.add(tx)
        await db.flush()
        tx_id = str(tx.id)
        await recalculate_account_balance(db, acc)

    item.last_seen_date = date.today()
    item.next_due_date = advance_recurring_due_date(item.next_due_date, item.cadence)
    await db.commit()
    await db.refresh(item)
    return {
        "item": _recurring_to_response(item).model_dump(mode="json"),
        "transaction_id": tx_id,
    }


@router.post("/detect", response_model=DetectRecurringResponse)
async def detect_recurring(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DetectRecurringResponse:
    return await detect_recurring_from_ledger(db, current_user)


@router.post("", response_model=RecurringItemResponse, status_code=status.HTTP_201_CREATED)
async def create_recurring(
    payload: RecurringCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RecurringItemResponse:
    item = RecurringItem(
        user_id=current_user.id,
        account_id=payload.account_id,
        category_id=payload.category_id,
        merchant_name=payload.merchant_name.strip(),
        amount=payload.amount,
        currency=payload.currency.upper(),
        direction=payload.direction,
        cadence=payload.cadence,
        next_due_date=payload.next_due_date,
        is_subscription=payload.is_subscription,
        auto_detected=False,
    )
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return _recurring_to_response(item)


@router.patch("/{item_id}", response_model=RecurringItemResponse)
async def update_recurring(
    item_id: UUID,
    payload: RecurringUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RecurringItemResponse:
    item = await db.scalar(
        select(RecurringItem).where(
            RecurringItem.id == item_id, RecurringItem.user_id == current_user.id
        )
    )
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Recurring item not found."
        )

    if payload.merchant_name is not None:
        item.merchant_name = payload.merchant_name.strip()
    if payload.amount is not None:
        item.amount = payload.amount
    if payload.cadence is not None:
        item.cadence = payload.cadence
    if payload.next_due_date is not None:
        item.next_due_date = payload.next_due_date
    if payload.category_id is not None:
        item.category_id = payload.category_id
    if payload.is_subscription is not None:
        item.is_subscription = payload.is_subscription
    if payload.is_active is not None:
        item.is_active = payload.is_active

    await db.commit()
    await db.refresh(item)
    return _recurring_to_response(item)


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_recurring(
    item_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    item = await db.scalar(
        select(RecurringItem).where(
            RecurringItem.id == item_id, RecurringItem.user_id == current_user.id
        )
    )
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Recurring item not found."
        )
    await db.delete(item)
    await db.commit()
