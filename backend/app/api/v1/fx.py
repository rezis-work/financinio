from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.services.fx_service import (
    compute_accounts_fx_summary,
    get_fx_rates_table,
    revalue_foreign_transactions,
)

router = APIRouter(prefix="/fx", tags=["Multi-Currency FX Engine"])


@router.get("/rates")
async def get_live_fx_rates(
    base: str | None = Query(default=None, max_length=3),
    force_refresh: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Fetch live NBG-backed FX rates table & dashboard ticker pairs."""
    target_base = (base or current_user.base_currency or "GEL").upper()
    return await get_fx_rates_table(target_base, force_refresh=force_refresh)


@router.get("/accounts-summary")
async def get_accounts_fx_summary(
    display_currency: str | None = Query(default=None, max_length=3),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Convert all active user accounts to display_currency with live daily FX revaluation delta."""
    return await compute_accounts_fx_summary(
        db, current_user, display_currency=display_currency
    )


@router.post("/revalue-transactions")
async def revalue_user_foreign_transactions(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Update fx_rate & base_amount on all foreign-currency transactions using live NBG cross-rates."""
    return await revalue_foreign_transactions(db, current_user)
