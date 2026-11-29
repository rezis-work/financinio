"""Real Portfolio & Crypto/Stock Holdings Service with Live Yahoo Pricing & FX Conversion."""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.markets import PortfolioHolding
from app.models.user import User
from app.services.fx_service import _get_gel_rate_map, cross_rate
from app.services.market_data_service import (
    UNIVERSE_BY_SYMBOL,
    fetch_multiple_charts,
    infer_asset_type,
    normalize_symbol,
)


async def get_portfolio_holdings_overview(
    db: AsyncSession,
    user: User,
    *,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Return live-priced real holdings, unrealized P&L, day P&L, and asset allocation."""
    rows = (
        await db.scalars(
            select(PortfolioHolding)
            .where(PortfolioHolding.user_id == user.id)
            .order_by(PortfolioHolding.created_at.desc())
        )
    ).all()

    base_ccy = user.base_currency.upper()
    if not rows:
        return {
            "base_currency": base_ccy,
            "total_market_value": "0.00",
            "total_cost_basis": "0.00",
            "total_unrealized_pnl": "0.00",
            "total_unrealized_pnl_pct": 0.0,
            "total_day_pnl": "0.00",
            "holdings_count": 0,
            "allocation": [],
            "holdings": [],
        }

    symbols = [r.symbol for r in rows]
    charts = await fetch_multiple_charts(symbols, range_str="1mo", force_refresh=force_refresh)
    gel_map, _, _, _ = await _get_gel_rate_map()

    total_val = Decimal("0.00")
    total_cost = Decimal("0.00")
    total_day_pnl = Decimal("0.00")
    alloc_by_type: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    enriched: list[dict[str, Any]] = []

    for h in rows:
        chart = charts.get(h.symbol)
        quote_ccy = (chart.currency if chart else h.currency or "USD").upper()
        fx_to_base = cross_rate(quote_ccy, base_ccy, gel_map)
        cost_fx_to_base = cross_rate(h.currency or quote_ccy, base_ccy, gel_map)

        live_price = Decimal(str(chart.price)) if chart and chart.price > 0 else h.avg_cost
        prev_close = Decimal(str(chart.previous_close)) if chart and chart.previous_close > 0 else live_price
        day_change_pct = float(chart.change_pct) if chart else 0.0

        native_val = (h.quantity * live_price).quantize(Decimal("0.01"))
        native_cost = (h.quantity * h.avg_cost).quantize(Decimal("0.01"))
        base_val = (native_val * fx_to_base).quantize(Decimal("0.01"))
        base_cost = (native_cost * cost_fx_to_base).quantize(Decimal("0.01"))
        unrealized_pnl = (base_val - base_cost).quantize(Decimal("0.01"))
        unrealized_pct = (
            round(float((unrealized_pnl / base_cost) * Decimal("100")), 2) if base_cost > 0 else 0.0
        )

        day_delta_native = (h.quantity * (live_price - prev_close)).quantize(Decimal("0.01"))
        day_delta_base = (day_delta_native * fx_to_base).quantize(Decimal("0.01"))

        total_val += base_val
        total_cost += base_cost
        total_day_pnl += day_delta_base
        alloc_by_type[h.asset_type] += base_val

        enriched.append(
            {
                "id": str(h.id),
                "account_id": str(h.account_id) if h.account_id else None,
                "symbol": h.symbol,
                "display_name": h.display_name,
                "asset_type": h.asset_type,
                "quantity": f"{h.quantity:.6f}".rstrip("0").rstrip("."),
                "avg_cost": f"{h.avg_cost:.4f}".rstrip("0").rstrip("."),
                "currency": quote_ccy,
                "live_price": f"{live_price:.4f}".rstrip("0").rstrip("."),
                "day_change_pct": round(day_change_pct, 2),
                "native_market_value": f"{native_val:.2f}",
                "market_value_base": f"{base_val:.2f}",
                "cost_basis_base": f"{base_cost:.2f}",
                "unrealized_pnl_base": f"{unrealized_pnl:.2f}",
                "unrealized_pnl_pct": unrealized_pct,
                "day_pnl_base": f"{day_delta_base:.2f}",
                "weight_pct": 0.0,
                "notes": h.notes,
                "quote_live": chart is not None,
            }
        )

    for item in enriched:
        val = Decimal(item["market_value_base"])
        item["weight_pct"] = (
            round(float((val / total_val) * Decimal("100")), 1) if total_val > 0 else 0.0
        )

    enriched.sort(key=lambda x: Decimal(x["market_value_base"]), reverse=True)

    total_pnl = (total_val - total_cost).quantize(Decimal("0.01"))
    total_pnl_pct = (
        round(float((total_pnl / total_cost) * Decimal("100")), 2) if total_cost > 0 else 0.0
    )

    allocation = [
        {
            "asset_type": atype,
            "market_value_base": f"{val:.2f}",
            "weight_pct": round(float((val / total_val) * Decimal("100")), 1) if total_val > 0 else 0.0,
        }
        for atype, val in sorted(alloc_by_type.items(), key=lambda x: x[1], reverse=True)
    ]

    return {
        "base_currency": base_ccy,
        "total_market_value": f"{total_val:.2f}",
        "total_cost_basis": f"{total_cost:.2f}",
        "total_unrealized_pnl": f"{total_pnl:.2f}",
        "total_unrealized_pnl_pct": total_pnl_pct,
        "total_day_pnl": f"{total_day_pnl:.2f}",
        "holdings_count": len(enriched),
        "allocation": allocation,
        "holdings": enriched,
    }


async def upsert_portfolio_holding(
    db: AsyncSession,
    user: User,
    *,
    symbol: str,
    quantity: Decimal,
    avg_cost: Decimal,
    display_name: str | None = None,
    asset_type: str | None = None,
    currency: str = "USD",
    account_id=None,
    notes: str | None = None,
) -> PortfolioHolding:
    norm = normalize_symbol(symbol)
    meta = UNIVERSE_BY_SYMBOL.get(norm)
    resolved_name = (display_name or (meta.display_name if meta else norm)).strip()[:120]
    resolved_type = (asset_type or infer_asset_type(norm)).strip().lower()[:20]

    existing = await db.scalar(
        select(PortfolioHolding).where(
            PortfolioHolding.user_id == user.id,
            PortfolioHolding.symbol == norm,
        )
    )
    if existing is not None:
        # Weighted average cost when adding to an existing holding lot
        total_qty = existing.quantity + quantity
        if total_qty > 0:
            weighted_cost = (
                (existing.quantity * existing.avg_cost) + (quantity * avg_cost)
            ) / total_qty
            existing.quantity = total_qty.quantize(Decimal("0.000001"))
            existing.avg_cost = weighted_cost.quantize(Decimal("0.0001"))
        if notes is not None:
            existing.notes = notes
        if account_id is not None:
            existing.account_id = account_id
        await db.commit()
        await db.refresh(existing)
        return existing

    holding = PortfolioHolding(
        user_id=user.id,
        account_id=account_id,
        symbol=norm,
        display_name=resolved_name,
        asset_type=resolved_type,
        quantity=quantity.quantize(Decimal("0.000001")),
        avg_cost=avg_cost.quantize(Decimal("0.0001")),
        currency=currency.upper()[:3],
        notes=notes,
    )
    db.add(holding)
    await db.commit()
    await db.refresh(holding)
    return holding
