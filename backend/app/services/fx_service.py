"""Live Multi-Currency FX Engine powered by Official NBG rates + cross-rate triangulation."""

from __future__ import annotations

import logging
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.finance import Account, Transaction
from app.models.user import User
from app.services.market_data_service import NbgForexRate, fetch_nbg_forex_rates

logger = logging.getLogger(__name__)

# Deterministic fallback rates (GEL per 1 unit of currency) used only if NBG API is unreachable
FALLBACK_GEL_PER_UNIT: dict[str, float] = {
    "GEL": 1.0,
    "USD": 2.7400,
    "EUR": 2.9400,
    "GBP": 3.4600,
    "CHF": 3.0900,
    "TRY": 0.0790,
    "AED": 0.7460,
    "JPY": 0.0178,
    "CAD": 1.9600,
    "AUD": 1.7800,
}

SUPPORTED_CURRENCIES = ("GEL", "USD", "EUR", "GBP", "CHF", "TRY", "AED", "JPY", "CAD", "AUD")


async def _get_gel_rate_map(
    *, force_refresh: bool = False
) -> tuple[dict[str, float], dict[str, float], str, str]:
    """Return `(gel_per_unit, daily_diff_gel_per_unit, valid_from, source)`."""
    nbg_rates: list[NbgForexRate] = []
    try:
        nbg_rates = await fetch_nbg_forex_rates(force_refresh=force_refresh)
    except Exception as exc:
        logger.warning("FX engine NBG lookup failed, using fallback rates: %s", exc)

    gel_map = dict(FALLBACK_GEL_PER_UNIT)
    diff_map: dict[str, float] = {"GEL": 0.0}
    valid_from = date.today().isoformat()
    source = "fallback"

    if nbg_rates:
        source = "nbg_official"
        for item in nbg_rates:
            if item.rate_per_unit > 0:
                gel_map[item.code.upper()] = float(item.rate_per_unit)
                diff_map[item.code.upper()] = float(item.diff) / max(1, item.quantity)
                if item.valid_from:
                    valid_from = item.valid_from

    return gel_map, diff_map, valid_from, source


def cross_rate(
    from_currency: str,
    to_currency: str,
    gel_per_unit: dict[str, float],
) -> Decimal:
    """Compute exact cross-rate: 1 unit of `from_currency` in `to_currency`."""
    src = (from_currency or "USD").upper()
    dst = (to_currency or "USD").upper()
    if src == dst:
        return Decimal("1.000000")

    src_gel = gel_per_unit.get(src)
    dst_gel = gel_per_unit.get(dst)
    if not src_gel or not dst_gel:
        return Decimal("1.000000")

    rate = Decimal(str(src_gel)) / Decimal(str(dst_gel))
    return rate.quantize(Decimal("0.000001"))


async def get_fx_rate(
    from_currency: str,
    to_currency: str,
    *,
    force_refresh: bool = False,
) -> Decimal:
    """Fetch live exchange rate for `1 from_currency -> to_currency`."""
    src = (from_currency or "USD").upper()
    dst = (to_currency or "USD").upper()
    if src == dst:
        return Decimal("1.000000")
    gel_map, _, _, _ = await _get_gel_rate_map(force_refresh=force_refresh)
    return cross_rate(src, dst, gel_map)


async def convert_amount(
    amount: Decimal,
    from_currency: str,
    to_currency: str,
) -> tuple[Decimal, Decimal]:
    """Convert `amount` from `from_currency` to `to_currency`, returning `(converted, fx_rate)`."""
    rate = await get_fx_rate(from_currency, to_currency)
    converted = (amount * rate).quantize(Decimal("0.01"))
    return converted, rate


async def get_fx_rates_table(
    base_currency: str = "GEL",
    *,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Return full live FX rates table relative to `base_currency` plus key ticker pairs."""
    base = (base_currency or "GEL").upper()
    gel_map, diff_map, valid_from, source = await _get_gel_rate_map(force_refresh=force_refresh)
    if base not in gel_map:
        base = "USD"

    rates_to_base: dict[str, float] = {}
    rates_from_base: dict[str, float] = {}
    for code in SUPPORTED_CURRENCIES:
        to_base = float(cross_rate(code, base, gel_map))
        from_base = float(cross_rate(base, code, gel_map))
        rates_to_base[code] = round(to_base, 6)
        rates_from_base[code] = round(from_base, 6)

    # Highlighted pairs for the Dashboard live FX ticker strip
    usd_gel = float(cross_rate("USD", "GEL", gel_map))
    eur_gel = float(cross_rate("EUR", "GEL", gel_map))
    gbp_gel = float(cross_rate("GBP", "GEL", gel_map))
    eur_usd = float(cross_rate("EUR", "USD", gel_map))

    def _pair_diff_pct(code: str) -> float:
        r = gel_map.get(code, 0.0)
        d = diff_map.get(code, 0.0)
        prev = r - d
        return round((d / prev) * 100.0, 3) if prev > 0 else 0.0

    ticker = [
        {
            "pair": "USD/GEL",
            "rate": round(usd_gel, 4),
            "diff": round(diff_map.get("USD", 0.0), 4),
            "diff_pct": _pair_diff_pct("USD"),
        },
        {
            "pair": "EUR/GEL",
            "rate": round(eur_gel, 4),
            "diff": round(diff_map.get("EUR", 0.0), 4),
            "diff_pct": _pair_diff_pct("EUR"),
        },
        {
            "pair": "GBP/GEL",
            "rate": round(gbp_gel, 4),
            "diff": round(diff_map.get("GBP", 0.0), 4),
            "diff_pct": _pair_diff_pct("GBP"),
        },
        {
            "pair": "EUR/USD",
            "rate": round(eur_usd, 4),
            "diff": round(_pair_diff_pct("EUR") - _pair_diff_pct("USD"), 4),
            "diff_pct": round(_pair_diff_pct("EUR") - _pair_diff_pct("USD"), 3),
        },
    ]

    return {
        "base_currency": base,
        "source": source,
        "valid_from": valid_from,
        "supported_currencies": list(SUPPORTED_CURRENCIES),
        "rates_to_base": rates_to_base,
        "rates_from_base": rates_from_base,
        "ticker": ticker,
    }


async def compute_accounts_fx_summary(
    db: AsyncSession,
    user: User,
    *,
    display_currency: str | None = None,
) -> dict[str, Any]:
    """Convert every active account to `display_currency` and compute daily FX revaluation impact."""
    target_ccy = (display_currency or user.base_currency or "USD").upper()
    gel_map, diff_map, valid_from, source = await _get_gel_rate_map()

    accounts = (
        await db.scalars(
            select(Account)
            .where(Account.user_id == user.id, Account.is_archived.is_(False))
            .order_by(Account.created_at.asc())
        )
    ).all()

    prev_gel_map = {
        code: max(0.00001, val - diff_map.get(code, 0.0)) for code, val in gel_map.items()
    }

    items: list[dict[str, Any]] = []
    total_converted = Decimal("0.00")
    total_daily_fx_pnl = Decimal("0.00")
    by_currency: dict[str, Decimal] = {}

    for acc in accounts:
        ccy = acc.currency.upper()
        rate = cross_rate(ccy, target_ccy, gel_map)
        prev_rate = cross_rate(ccy, target_ccy, prev_gel_map)
        converted = (acc.current_balance * rate).quantize(Decimal("0.01"))
        prev_converted = (acc.current_balance * prev_rate).quantize(Decimal("0.01"))
        daily_fx_delta = (converted - prev_converted).quantize(Decimal("0.01"))

        if acc.type in ("credit", "loan"):
            signed_conv = -abs(converted) if converted > 0 else converted
        else:
            signed_conv = converted

        total_converted += signed_conv
        total_daily_fx_pnl += daily_fx_delta
        by_currency[ccy] = by_currency.get(ccy, Decimal("0.00")) + converted

        items.append(
            {
                "account_id": str(acc.id),
                "name": acc.name,
                "type": acc.type,
                "currency": ccy,
                "native_balance": f"{acc.current_balance:.2f}",
                "fx_rate": f"{rate:.6f}",
                "converted_balance": f"{converted:.2f}",
                "daily_fx_delta": f"{daily_fx_delta:.2f}",
                "is_foreign": ccy != target_ccy,
            }
        )

    exposure = [
        {
            "currency": ccy,
            "converted_total": f"{val:.2f}",
            "share_pct": round(
                float((abs(val) / sum((abs(v) for v in by_currency.values()), Decimal("0.01"))) * 100),
                1,
            ),
        }
        for ccy, val in sorted(by_currency.items(), key=lambda x: abs(x[1]), reverse=True)
    ]

    return {
        "display_currency": target_ccy,
        "source": source,
        "valid_from": valid_from,
        "total_net_converted": f"{total_converted:.2f}",
        "total_daily_fx_pnl": f"{total_daily_fx_pnl:.2f}",
        "currency_exposure": exposure,
        "accounts": items,
    }


async def revalue_foreign_transactions(db: AsyncSession, user: User) -> dict[str, Any]:
    """Recompute `fx_rate` and `base_amount` for all user transactions in foreign currencies."""
    base = user.base_currency.upper()
    gel_map, _, valid_from, source = await _get_gel_rate_map()

    txs = (
        await db.scalars(
            select(Transaction).where(
                Transaction.user_id == user.id,
                Transaction.currency != base,
            )
        )
    ).all()

    updated = 0
    for tx in txs:
        rate = cross_rate(tx.currency, base, gel_map)
        new_base = (tx.amount * rate).quantize(Decimal("0.01"))
        if tx.fx_rate != rate or tx.base_amount != new_base:
            tx.fx_rate = rate
            tx.base_amount = new_base
            updated += 1

    if updated:
        await db.commit()

    return {
        "base_currency": base,
        "updated_transactions": updated,
        "total_foreign_transactions": len(txs),
        "source": source,
        "valid_from": valid_from,
    }
