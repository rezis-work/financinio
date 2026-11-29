"""Split Bills & 'Who Owes Me?' IOU Tracker API."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.base import utcnow
from app.models.finance import Account, Transaction
from app.models.splits import SplitExpense
from app.models.user import User
from app.services.fx_service import _get_gel_rate_map, cross_rate
from app.services.ledger_service import (
    compute_transaction_fingerprint,
    normalize_merchant_name,
    recalculate_account_balance,
)

router = APIRouter(prefix="/splits", tags=["Split Bills & IOUs"])


class SplitParticipantInput(BaseModel):
    counterparty: str = Field(min_length=1, max_length=120)
    share_amount: Decimal | None = Field(default=None, gt=Decimal("0"))


class SplitCreateRequest(BaseModel):
    transaction_id: UUID | None = None
    title: str = Field(min_length=1, max_length=160)
    total_amount: Decimal = Field(gt=Decimal("0"))
    currency: str = Field(default="GEL", min_length=3, max_length=3)
    direction: Literal["owed_to_me", "i_owe"] = "owed_to_me"
    occurred_at: date | None = None
    include_self_in_equal_split: bool = True
    participants: list[SplitParticipantInput] = Field(min_length=1, max_length=20)
    notes: str | None = Field(default=None, max_length=500)


class SplitSettleRequest(BaseModel):
    amount: Decimal | None = Field(default=None, gt=Decimal("0"))
    record_reimbursement_account_id: UUID | None = None


def _split_to_dict(s: SplitExpense) -> dict:
    remaining = max(Decimal("0.00"), s.share_amount - s.settled_amount).quantize(Decimal("0.01"))
    return {
        "id": str(s.id),
        "transaction_id": str(s.transaction_id) if s.transaction_id else None,
        "title": s.title,
        "counterparty": s.counterparty,
        "direction": s.direction,
        "total_amount": f"{s.total_amount:.2f}",
        "share_amount": f"{s.share_amount:.2f}",
        "settled_amount": f"{s.settled_amount:.2f}",
        "remaining_amount": f"{remaining:.2f}",
        "currency": s.currency,
        "occurred_at": s.occurred_at.isoformat(),
        "status": s.status,
        "settled_at": s.settled_at.isoformat() if s.settled_at else None,
        "notes": s.notes,
    }


@router.get("")
async def list_splits(
    status_filter: str = Query(default="all", max_length=16),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    rows = (
        await db.scalars(
            select(SplitExpense)
            .where(SplitExpense.user_id == current_user.id)
            .order_by(SplitExpense.status.asc(), SplitExpense.occurred_at.desc(), SplitExpense.created_at.desc())
        )
    ).all()

    base_ccy = current_user.base_currency.upper()
    gel_map, _, _, _ = await _get_gel_rate_map()

    total_owed_to_me = Decimal("0.00")
    total_i_owe = Decimal("0.00")
    person_net: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    person_open_count: dict[str, int] = defaultdict(int)
    open_count = 0

    for s in rows:
        rem = max(Decimal("0.00"), s.share_amount - s.settled_amount)
        if rem > 0 and s.status != "settled":
            open_count += 1
            rate = cross_rate(s.currency, base_ccy, gel_map)
            rem_base = (rem * rate).quantize(Decimal("0.01"))
            person_key = s.counterparty.strip()
            person_open_count[person_key] += 1
            if s.direction == "owed_to_me":
                total_owed_to_me += rem_base
                person_net[person_key] += rem_base
            else:
                total_i_owe += rem_base
                person_net[person_key] -= rem_base

    by_person = [
        {
            "counterparty": name,
            "net_base": f"{net:.2f}",
            "direction": "owes_you" if net >= 0 else "you_owe",
            "open_items": person_open_count[name],
        }
        for name, net in sorted(person_net.items(), key=lambda x: abs(x[1]), reverse=True)
    ]

    filtered = rows
    if status_filter == "open":
        filtered = [r for r in rows if r.status != "settled"]
    elif status_filter == "settled":
        filtered = [r for r in rows if r.status == "settled"]

    return {
        "base_currency": base_ccy,
        "total_owed_to_me": f"{total_owed_to_me:.2f}",
        "total_i_owe": f"{total_i_owe:.2f}",
        "net_balance": f"{(total_owed_to_me - total_i_owe):.2f}",
        "open_count": open_count,
        "by_person": by_person,
        "items": [_split_to_dict(s) for s in filtered],
    }


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_split_expenses(
    payload: SplitCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Create one or more split/IOU records (equal split or custom per-person shares)."""
    occ = payload.occurred_at or date.today()
    ccy = payload.currency.upper()
    total = payload.total_amount.quantize(Decimal("0.01"))

    if payload.transaction_id is not None:
        tx = await db.scalar(
            select(Transaction).where(
                Transaction.id == payload.transaction_id, Transaction.user_id == current_user.id
            )
        )
        if tx is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found.")
        occ = payload.occurred_at or tx.occurred_at
        ccy = tx.currency.upper()

    divisor = len(payload.participants) + (1 if payload.include_self_in_equal_split else 0)
    equal_share = (total / Decimal(str(max(1, divisor)))).quantize(Decimal("0.01"))

    created: list[SplitExpense] = []
    for p in payload.participants:
        share = (
            p.share_amount.quantize(Decimal("0.01"))
            if p.share_amount is not None
            else equal_share
        )
        row = SplitExpense(
            user_id=current_user.id,
            transaction_id=payload.transaction_id,
            title=payload.title.strip()[:160],
            counterparty=p.counterparty.strip()[:120],
            direction=payload.direction,
            total_amount=total,
            share_amount=share,
            settled_amount=Decimal("0.00"),
            currency=ccy,
            occurred_at=occ,
            status="open",
            notes=payload.notes.strip()[:500] if payload.notes else None,
        )
        db.add(row)
        created.append(row)

    await db.commit()
    for r in created:
        await db.refresh(r)

    return {"created_count": len(created), "items": [_split_to_dict(r) for r in created]}


@router.post("/{split_id}/settle")
async def settle_split_expense(
    split_id: UUID,
    payload: SplitSettleRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Record a full or partial settlement (and optionally log the reimbursement in your ledger)."""
    row = await db.scalar(
        select(SplitExpense).where(
            SplitExpense.id == split_id, SplitExpense.user_id == current_user.id
        )
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Split entry not found.")

    remaining = max(Decimal("0.00"), row.share_amount - row.settled_amount)
    pay_amt = (
        min(remaining, payload.amount.quantize(Decimal("0.01")))
        if payload.amount is not None
        else remaining
    )
    if pay_amt <= 0:
        return {"item": _split_to_dict(row), "reimbursement_transaction_id": None}

    row.settled_amount = (row.settled_amount + pay_amt).quantize(Decimal("0.01"))
    if row.settled_amount >= row.share_amount:
        row.settled_amount = row.share_amount
        row.status = "settled"
        row.settled_at = utcnow()
    else:
        row.status = "partial"

    reimb_tx_id: str | None = None
    if payload.record_reimbursement_account_id is not None:
        acc = await db.scalar(
            select(Account).where(
                Account.id == payload.record_reimbursement_account_id,
                Account.user_id == current_user.id,
            )
        )
        if acc is not None:
            gel_map, _, _, _ = await _get_gel_rate_map()
            rate = cross_rate(row.currency, current_user.base_currency, gel_map)
            base_amt = (pay_amt * rate).quantize(Decimal("0.01"))
            tx_dir = "inflow" if row.direction == "owed_to_me" else "outflow"
            merchant = f"Split Settlement: {row.counterparty}"
            today = date.today()
            fp = compute_transaction_fingerprint(
                account_id=acc.id,
                occurred_at=today,
                amount=pay_amt,
                direction=tx_dir,
                merchant_raw=merchant,
            )
            tx = Transaction(
                user_id=current_user.id,
                account_id=acc.id,
                amount=pay_amt,
                currency=row.currency,
                base_amount=base_amt,
                fx_rate=rate,
                direction=tx_dir,
                occurred_at=today,
                merchant_raw=merchant,
                merchant_clean=normalize_merchant_name(merchant),
                description=f"Settlement for {row.title}",
                tags=["split-settlement"],
                fingerprint=fp,
            )
            db.add(tx)
            await db.flush()
            reimb_tx_id = str(tx.id)
            await recalculate_account_balance(db, acc)

    await db.commit()
    await db.refresh(row)
    return {"item": _split_to_dict(row), "reimbursement_transaction_id": reimb_tx_id}


@router.delete("/{split_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_split_expense(
    split_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    row = await db.scalar(
        select(SplitExpense).where(
            SplitExpense.id == split_id, SplitExpense.user_id == current_user.id
        )
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Split entry not found.")
    await db.delete(row)
    await db.commit()
