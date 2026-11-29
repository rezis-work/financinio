"""Spending Heatmap, Merchant Intelligence & Printable Executive CFO Scorecard API."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.services.analytics_service import build_executive_cfo_report, build_spending_analytics

router = APIRouter(prefix="/analytics", tags=["Analytics, Heatmap & CFO Report"])


@router.get("/overview")
async def get_analytics_overview(
    days: int = Query(default=365, ge=30, le=365),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """365-Day spending heatmap, no-spend streaks, weekday habits & Merchant Intelligence."""
    return await build_spending_analytics(db, current_user, days=days)


@router.get("/cfo-report")
async def get_cfo_report(
    month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Print-ready Executive CFO Monthly Scorecard payload for PDF export."""
    return await build_executive_cfo_report(db, current_user, month=month)
