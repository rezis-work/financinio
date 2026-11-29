from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.markets import PortfolioHolding
from app.models.planning import FinancialGoal
from app.models.user import User
from app.schemas.planning import (
    DebtPayoffComparisonResponse,
    DebtPayoffRequest,
    GoalContributeRequest,
    GoalCreate,
    GoalResponse,
    GoalUpdate,
    NetWorthOverviewResponse,
    NetWorthSnapshotResponse,
    WhatIfRequest,
    WhatIfResponse,
)
from app.services.planning_service import (
    capture_net_worth_snapshot,
    enrich_goal,
    get_net_worth_overview,
    simulate_debt_payoff,
    simulate_what_if,
)
from app.services.portfolio_service import (
    get_portfolio_holdings_overview,
    upsert_portfolio_holding,
)

router = APIRouter(prefix="/wealth", tags=["Wealth, Goals & Simulators"])


# --- Net Worth ---


@router.get("/net-worth", response_model=NetWorthOverviewResponse)
async def net_worth_overview(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> NetWorthOverviewResponse:
    return await get_net_worth_overview(db, current_user)


@router.post(
    "/net-worth/snapshot",
    response_model=NetWorthSnapshotResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_net_worth_snapshot(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> NetWorthSnapshotResponse:
    return await capture_net_worth_snapshot(db, current_user)


# --- Financial Goals ---


@router.get("/goals", response_model=list[GoalResponse])
async def list_goals(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[GoalResponse]:
    goals = (
        await db.scalars(
            select(FinancialGoal)
            .where(FinancialGoal.user_id == current_user.id)
            .order_by(FinancialGoal.is_completed.asc(), FinancialGoal.created_at.desc())
        )
    ).all()
    return [enrich_goal(g) for g in goals]


@router.post("/goals", response_model=GoalResponse, status_code=status.HTTP_201_CREATED)
async def create_goal(
    payload: GoalCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> GoalResponse:
    goal = FinancialGoal(
        user_id=current_user.id,
        linked_account_id=payload.linked_account_id,
        name=payload.name.strip(),
        goal_type=payload.goal_type,
        target_amount=payload.target_amount,
        current_amount=payload.current_amount,
        monthly_contribution=payload.monthly_contribution,
        target_date=payload.target_date,
        color=payload.color,
        is_completed=payload.current_amount >= payload.target_amount,
    )
    db.add(goal)
    await db.commit()
    await db.refresh(goal)
    return enrich_goal(goal)


@router.patch("/goals/{goal_id}", response_model=GoalResponse)
async def update_goal(
    goal_id: UUID,
    payload: GoalUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> GoalResponse:
    goal = await db.scalar(
        select(FinancialGoal).where(
            FinancialGoal.id == goal_id, FinancialGoal.user_id == current_user.id
        )
    )
    if goal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Goal not found.")

    if payload.name is not None:
        goal.name = payload.name.strip()
    if payload.goal_type is not None:
        goal.goal_type = payload.goal_type
    if payload.target_amount is not None:
        goal.target_amount = payload.target_amount
    if payload.current_amount is not None:
        goal.current_amount = payload.current_amount
    if payload.monthly_contribution is not None:
        goal.monthly_contribution = payload.monthly_contribution
    if payload.target_date is not None:
        goal.target_date = payload.target_date
    if payload.linked_account_id is not None:
        goal.linked_account_id = payload.linked_account_id
    if payload.color is not None:
        goal.color = payload.color
    if payload.is_completed is not None:
        goal.is_completed = payload.is_completed
    elif goal.current_amount >= goal.target_amount:
        goal.is_completed = True

    await db.commit()
    await db.refresh(goal)
    return enrich_goal(goal)


@router.post("/goals/{goal_id}/contribute", response_model=GoalResponse)
async def contribute_to_goal(
    goal_id: UUID,
    payload: GoalContributeRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> GoalResponse:
    goal = await db.scalar(
        select(FinancialGoal).where(
            FinancialGoal.id == goal_id, FinancialGoal.user_id == current_user.id
        )
    )
    if goal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Goal not found.")

    goal.current_amount += payload.amount
    if goal.current_amount >= goal.target_amount:
        goal.is_completed = True
    await db.commit()
    await db.refresh(goal)
    return enrich_goal(goal)


@router.delete("/goals/{goal_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_goal(
    goal_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    goal = await db.scalar(
        select(FinancialGoal).where(
            FinancialGoal.id == goal_id, FinancialGoal.user_id == current_user.id
        )
    )
    if goal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Goal not found.")
    await db.delete(goal)
    await db.commit()


# --- Simulators ---


@router.post("/simulate/debt-payoff", response_model=DebtPayoffComparisonResponse)
async def run_debt_payoff_simulation(
    payload: DebtPayoffRequest,
    current_user: User = Depends(get_current_user),
) -> DebtPayoffComparisonResponse:
    return simulate_debt_payoff(payload)


@router.post("/simulate/what-if", response_model=WhatIfResponse)
async def run_what_if_simulation(
    payload: WhatIfRequest,
    current_user: User = Depends(get_current_user),
) -> WhatIfResponse:
    return simulate_what_if(payload)


# --- Real Portfolio Holdings Tracker ---


class HoldingCreateRequest(BaseModel):
    symbol: str = Field(min_length=1, max_length=24)
    display_name: str | None = Field(default=None, max_length=120)
    asset_type: str | None = Field(default=None, max_length=20)
    quantity: Decimal = Field(gt=Decimal("0"))
    avg_cost: Decimal = Field(gt=Decimal("0"))
    currency: str = Field(default="USD", min_length=3, max_length=3)
    account_id: UUID | None = None
    notes: str | None = Field(default=None, max_length=500)


class HoldingUpdateRequest(BaseModel):
    display_name: str | None = Field(default=None, max_length=120)
    asset_type: str | None = Field(default=None, max_length=20)
    quantity: Decimal | None = Field(default=None, gt=Decimal("0"))
    avg_cost: Decimal | None = Field(default=None, gt=Decimal("0"))
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    notes: str | None = Field(default=None, max_length=500)


@router.get("/holdings")
async def list_portfolio_holdings(
    force_refresh: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """List user's real-world stock, ETF, crypto & gold holdings priced live via Yahoo + NBG FX."""
    return await get_portfolio_holdings_overview(db, current_user, force_refresh=force_refresh)


@router.post("/holdings", status_code=status.HTTP_201_CREATED)
async def add_portfolio_holding(
    payload: HoldingCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Add a new real holding (or average into an existing symbol lot)."""
    holding = await upsert_portfolio_holding(
        db,
        current_user,
        symbol=payload.symbol,
        quantity=payload.quantity,
        avg_cost=payload.avg_cost,
        display_name=payload.display_name,
        asset_type=payload.asset_type,
        currency=payload.currency,
        account_id=payload.account_id,
        notes=payload.notes,
    )
    return {
        "id": str(holding.id),
        "symbol": holding.symbol,
        "display_name": holding.display_name,
        "asset_type": holding.asset_type,
        "quantity": f"{holding.quantity:.6f}".rstrip("0").rstrip("."),
        "avg_cost": f"{holding.avg_cost:.4f}".rstrip("0").rstrip("."),
        "currency": holding.currency,
        "notes": holding.notes,
    }


@router.patch("/holdings/{holding_id}")
async def update_portfolio_holding(
    holding_id: UUID,
    payload: HoldingUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    holding = await db.scalar(
        select(PortfolioHolding).where(
            PortfolioHolding.id == holding_id, PortfolioHolding.user_id == current_user.id
        )
    )
    if holding is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Holding not found.")

    if payload.display_name is not None:
        holding.display_name = payload.display_name.strip()[:120]
    if payload.asset_type is not None:
        holding.asset_type = payload.asset_type.strip().lower()[:20]
    if payload.quantity is not None:
        holding.quantity = payload.quantity.quantize(Decimal("0.000001"))
    if payload.avg_cost is not None:
        holding.avg_cost = payload.avg_cost.quantize(Decimal("0.0001"))
    if payload.currency is not None:
        holding.currency = payload.currency.upper()[:3]
    if payload.notes is not None:
        holding.notes = payload.notes

    await db.commit()
    await db.refresh(holding)
    return {
        "id": str(holding.id),
        "symbol": holding.symbol,
        "display_name": holding.display_name,
        "asset_type": holding.asset_type,
        "quantity": f"{holding.quantity:.6f}".rstrip("0").rstrip("."),
        "avg_cost": f"{holding.avg_cost:.4f}".rstrip("0").rstrip("."),
        "currency": holding.currency,
        "notes": holding.notes,
    }


@router.delete("/holdings/{holding_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_portfolio_holding(
    holding_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    holding = await db.scalar(
        select(PortfolioHolding).where(
            PortfolioHolding.id == holding_id, PortfolioHolding.user_id == current_user.id
        )
    )
    if holding is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Holding not found.")
    await db.delete(holding)
    await db.commit()
