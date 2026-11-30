"""Bank Loan, Mortgage & Refinancing Studio API (/api/v1/loans)."""

from __future__ import annotations

import csv
import io
from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.loans import TrackedLoan
from app.models.user import User
from app.services.loan_service import (
    LoanInput,
    compare_loan_offers,
    create_tracked_loan,
    fetch_live_benchmarks,
    record_loan_extra_payment,
    serialize_tracked_loan,
    simulate_loan,
)

router = APIRouter(prefix="/loans", tags=["Bank Loans, Mortgage & Refinancing Studio"])


class LumpSumItemIn(BaseModel):
    month: int = Field(ge=1, le=600)
    amount: float = Field(gt=0)
    label: str | None = Field(default=None, max_length=80)


class LoanSimulationRequest(BaseModel):
    name: str = Field(default="Loan Scenario", max_length=160)
    lender_name: str = Field(default="Bank Offer", max_length=120)
    loan_type: Literal["mortgage", "consumer", "auto", "business", "custom"] = "mortgage"
    currency: str = Field(default="GEL", min_length=3, max_length=3)
    principal: float = Field(gt=0, le=50_000_000)
    down_payment: float = Field(default=0.0, ge=0, le=50_000_000)
    term_months: int = Field(ge=1, le=480)
    repayment_method: Literal["annuity", "differentiated"] = "annuity"
    rate_type: Literal["fixed", "floating", "hybrid"] = "fixed"
    nominal_rate_pct: float = Field(default=11.5, ge=0, le=100)
    index_name: Literal["nbg_refi", "sofr", "euribor", "none"] = "none"
    index_rate_pct: float = Field(default=0.0, ge=0, le=50)
    spread_pct: float = Field(default=0.0, ge=0, le=50)
    hybrid_fixed_months: int = Field(default=0, ge=0, le=360)
    hybrid_followup_rate_pct: float = Field(default=0.0, ge=0, le=100)
    origination_fee_pct: float = Field(default=0.0, ge=0, le=20)
    origination_fee_flat: float = Field(default=0.0, ge=0, le=1_000_000)
    notary_appraisal_fee: float = Field(default=0.0, ge=0, le=1_000_000)
    monthly_insurance_pct: float = Field(default=0.0, ge=0, le=5)
    early_repayment_fee_pct: float = Field(default=2.0, ge=0, le=10)
    grace_months: int = Field(default=0, ge=0, le=24)
    grace_mode: Literal["interest_only", "deferred_capitalized"] = "interest_only"
    start_date: date = Field(default_factory=date.today)
    payment_day: int = Field(default=15, ge=1, le=28)
    extra_monthly_payment: float = Field(default=0.0, ge=0, le=10_000_000)
    extra_payment_strategy: Literal["shorten_term", "reduce_payment"] = "shorten_term"
    lump_sum_payments: list[LumpSumItemIn] = Field(default_factory=list)


class LoanCompareRequest(BaseModel):
    offers: list[LoanSimulationRequest] = Field(min_length=2, max_length=3)


class TrackedLoanCreateRequest(LoanSimulationRequest):
    activate_in_ledger: bool = True
    notes: str | None = Field(default=None, max_length=600)


class ExtraPaymentRequest(BaseModel):
    amount: Decimal = Field(gt=Decimal("0"))
    note: str | None = Field(default=None, max_length=240)


def _to_loan_input(req: LoanSimulationRequest) -> LoanInput:
    return LoanInput(
        name=req.name,
        lender_name=req.lender_name,
        loan_type=req.loan_type,
        currency=req.currency.upper(),
        principal=req.principal,
        down_payment=req.down_payment,
        term_months=req.term_months,
        repayment_method=req.repayment_method,
        rate_type=req.rate_type,
        nominal_rate_pct=req.nominal_rate_pct,
        index_name=req.index_name,
        index_rate_pct=req.index_rate_pct,
        spread_pct=req.spread_pct,
        hybrid_fixed_months=req.hybrid_fixed_months,
        hybrid_followup_rate_pct=req.hybrid_followup_rate_pct,
        origination_fee_pct=req.origination_fee_pct,
        origination_fee_flat=req.origination_fee_flat,
        notary_appraisal_fee=req.notary_appraisal_fee,
        monthly_insurance_pct=req.monthly_insurance_pct,
        early_repayment_fee_pct=req.early_repayment_fee_pct,
        grace_months=req.grace_months,
        grace_mode=req.grace_mode,
        start_date=req.start_date,
        payment_day=req.payment_day,
        extra_monthly_payment=req.extra_monthly_payment,
        extra_payment_strategy=req.extra_payment_strategy,
        lump_sum_payments=[ls.model_dump() for ls in req.lump_sum_payments],
    )


@router.get("/benchmarks")
async def get_benchmarks(
    current_user: User = Depends(get_current_user),
) -> dict:
    return await fetch_live_benchmarks()


@router.post("/simulate")
async def run_loan_simulation(
    payload: LoanSimulationRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await simulate_loan(db, current_user, _to_loan_input(payload))


@router.post("/compare")
async def compare_offers(
    payload: LoanCompareRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await compare_loan_offers(db, current_user, [_to_loan_input(o) for o in payload.offers])


@router.post("/export-csv")
async def export_schedule_csv(
    payload: LoanSimulationRequest,
    current_user: User = Depends(get_current_user),
) -> Response:
    sim = await simulate_loan(
        None, None, _to_loan_input(payload), include_schedule=True, include_affordability=False
    )
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(
        [
            "Month",
            "Payment Date",
            "Rate %",
            "Scheduled Payment",
            "Principal",
            "Interest",
            "Insurance",
            "Extra Payment",
            "Early Fee",
            "Total Outflow",
            "Remaining Balance",
        ]
    )
    for row in sim["schedule"]:
        w.writerow(
            [
                row["month"],
                row["date"],
                row["rate_pct"],
                row["payment"],
                row["principal"],
                row["interest"],
                row["insurance"],
                row["extra_payment"],
                row["early_fee"],
                row["total_outflow"],
                row["remaining_balance"],
            ]
        )
    return Response(
        content=buf.getvalue().encode("utf-8-sig"),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="financinio_loan_amortization.csv"'},
    )


@router.get("")
async def list_tracked_loans(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    rows = (
        await db.scalars(
            select(TrackedLoan)
            .where(TrackedLoan.user_id == current_user.id)
            .order_by(TrackedLoan.created_at.desc())
        )
    ).all()
    items = [serialize_tracked_loan(r) for r in rows]
    return {"count": len(items), "items": items}


@router.post("", status_code=status.HTTP_201_CREATED)
async def save_tracked_loan(
    payload: TrackedLoanCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await create_tracked_loan(
        db,
        current_user,
        _to_loan_input(payload),
        activate_in_ledger=payload.activate_in_ledger,
        notes=payload.notes,
    )


@router.post("/{loan_id}/extra-payment")
async def log_extra_payment(
    loan_id: UUID,
    payload: ExtraPaymentRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await record_loan_extra_payment(
            db, current_user, loan_id, amount=payload.amount, note=payload.note
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.delete("/{loan_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_tracked_loan(
    loan_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    loan = await db.scalar(
        select(TrackedLoan).where(TrackedLoan.id == loan_id, TrackedLoan.user_id == current_user.id)
    )
    if loan is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tracked loan not found.")
    await db.delete(loan)
    await db.commit()
