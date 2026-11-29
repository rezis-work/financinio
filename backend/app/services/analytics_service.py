"""365-Day Spending Heatmap, Merchant Intelligence & Executive CFO Report Service."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.finance import Category, Transaction
from app.models.planning import FinancialGoal
from app.models.user import User
from app.services.financial_health_service import compute_financial_health_profile
from app.services.planning_service import (
    enrich_goal,
    get_budget_overview,
    get_net_worth_overview,
    get_recurring_overview,
)
from app.services.tax_service import build_tax_summary


async def build_spending_analytics(
    db: AsyncSession,
    user: User,
    *,
    days: int = 365,
) -> dict[str, Any]:
    """Compute 365-day spending heatmap, no-spend streaks, weekday habits & merchant intelligence."""
    days = max(30, min(365, days))
    today = date.today()
    start_d = today - timedelta(days=days - 1)
    q_recent_start = today - timedelta(days=90)
    q_prior_start = today - timedelta(days=180)

    categories = {
        c.id: c.name
        for c in (await db.scalars(select(Category).where(Category.user_id == user.id))).all()
    }

    txs = (
        await db.scalars(
            select(Transaction)
            .where(
                Transaction.user_id == user.id,
                Transaction.direction == "outflow",
                Transaction.is_transfer.is_(False),
                Transaction.parent_transaction_id.is_(None),
                Transaction.occurred_at >= start_d,
                Transaction.occurred_at <= today,
            )
            .order_by(Transaction.occurred_at.asc())
        )
    ).all()

    daily_spend: dict[date, Decimal] = defaultdict(lambda: Decimal("0.00"))
    daily_count: dict[date, int] = defaultdict(int)
    weekday_totals: dict[int, Decimal] = defaultdict(lambda: Decimal("0.00"))
    weekday_days: dict[int, int] = defaultdict(int)

    # Merchant Intelligence accumulators
    m_total: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    m_count: dict[str, int] = defaultdict(int)
    m_recent90: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    m_prior90: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    m_last_seen: dict[str, date] = {}
    m_cat: dict[str, str] = {}

    for tx in txs:
        amt = tx.base_amount
        daily_spend[tx.occurred_at] += amt
        daily_count[tx.occurred_at] += 1
        weekday_totals[tx.occurred_at.weekday()] += amt

        m = tx.merchant_clean.strip() or tx.merchant_raw.strip() or "Merchant"
        m_total[m] += amt
        m_count[m] += 1
        m_last_seen[m] = tx.occurred_at
        if tx.category_id and tx.category_id in categories:
            m_cat[m] = categories[tx.category_id]
        if tx.occurred_at >= q_recent_start:
            m_recent90[m] += amt
        elif tx.occurred_at >= q_prior_start:
            m_prior90[m] += amt

    # Count how many of each weekday exist in the window
    for i in range(days):
        d = start_d + timedelta(days=i)
        weekday_days[d.weekday()] += 1

    # Heatmap quantile thresholds from non-zero spend days
    nonzero = sorted(float(v) for v in daily_spend.values() if v > 0)
    if nonzero:
        p25 = nonzero[int(len(nonzero) * 0.25)]
        p50 = nonzero[int(len(nonzero) * 0.50)]
        p80 = nonzero[int(len(nonzero) * 0.80)]
    else:
        p25 = p50 = p80 = 0.0

    def _level(val: float) -> int:
        if val <= 0:
            return 0
        if val <= p25:
            return 1
        if val <= p50:
            return 2
        if val <= p80:
            return 3
        return 4

    heatmap: list[dict[str, Any]] = []
    longest_streak = 0
    running_streak = 0
    total_no_spend = 0
    total_spend_sum = Decimal("0.00")
    peak_day_date: str | None = None
    peak_day_amt = Decimal("0.00")

    for i in range(days):
        d = start_d + timedelta(days=i)
        amt = daily_spend.get(d, Decimal("0.00"))
        cnt = daily_count.get(d, 0)
        total_spend_sum += amt

        if amt <= 0:
            total_no_spend += 1
            running_streak += 1
            if running_streak > longest_streak:
                longest_streak = running_streak
        else:
            running_streak = 0
            if amt > peak_day_amt:
                peak_day_amt = amt
                peak_day_date = d.isoformat()

        heatmap.append(
            {
                "date": d.isoformat(),
                "weekday": d.weekday(),  # 0=Mon..6=Sun
                "amount": f"{amt:.2f}",
                "count": cnt,
                "level": _level(float(amt)),
            }
        )

    current_no_spend_streak = running_streak

    # Weekday breakdown (Mon..Sun)
    wd_names = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
    weekday_breakdown = []
    weekday_avg_list = []
    weekend_avg_list = []
    for idx, label in enumerate(wd_names):
        tot = weekday_totals.get(idx, Decimal("0.00"))
        n_days = max(1, weekday_days.get(idx, 1))
        avg = (tot / Decimal(str(n_days))).quantize(Decimal("0.01"))
        share = (
            round(float((tot / total_spend_sum) * Decimal("100")), 1)
            if total_spend_sum > 0
            else 0.0
        )
        weekday_breakdown.append(
            {
                "weekday": label,
                "total": f"{tot:.2f}",
                "avg_per_day": f"{avg:.2f}",
                "share_pct": share,
                "is_weekend": idx >= 5,
            }
        )
        if idx < 5:
            weekday_avg_list.append(float(avg))
        else:
            weekend_avg_list.append(float(avg))

    avg_wd = sum(weekday_avg_list) / max(1, len(weekday_avg_list))
    avg_we = sum(weekend_avg_list) / max(1, len(weekend_avg_list))
    weekend_premium_pct = (
        round(((avg_we - avg_wd) / avg_wd) * 100.0, 1) if avg_wd > 0 else 0.0
    )

    # Top 25 Merchant Intelligence leaderboard
    merchants = []
    for name, tot in sorted(m_total.items(), key=lambda x: x[1], reverse=True)[:25]:
        cnt = m_count[name]
        avg_ticket = (tot / Decimal(str(cnt))).quantize(Decimal("0.01"))
        rec90 = m_recent90.get(name, Decimal("0.00"))
        pri90 = m_prior90.get(name, Decimal("0.00"))
        qoq_pct: float | None = None
        if pri90 > 0:
            qoq_pct = round(float(((rec90 - pri90) / pri90) * Decimal("100")), 1)
        merchants.append(
            {
                "merchant": name,
                "category": m_cat.get(name, "Uncategorized"),
                "order_count": cnt,
                "total_spent": f"{tot:.2f}",
                "avg_ticket": f"{avg_ticket:.2f}",
                "last_visit": m_last_seen[name].isoformat(),
                "qoq_change_pct": qoq_pct,
                "share_pct": round(
                    float((tot / total_spend_sum) * Decimal("100")), 1
                )
                if total_spend_sum > 0
                else 0.0,
            }
        )

    avg_daily = (total_spend_sum / Decimal(str(days))).quantize(Decimal("0.01"))

    return {
        "base_currency": user.base_currency,
        "days": days,
        "total_spent": f"{total_spend_sum:.2f}",
        "avg_daily_spend": f"{avg_daily:.2f}",
        "total_transactions": len(txs),
        "total_no_spend_days": total_no_spend,
        "longest_no_spend_streak": longest_streak,
        "current_no_spend_streak": current_no_spend_streak,
        "peak_day": {"date": peak_day_date, "amount": f"{peak_day_amt:.2f}"} if peak_day_date else None,
        "weekend_premium_pct": weekend_premium_pct,
        "weekday_breakdown": weekday_breakdown,
        "heatmap": heatmap,
        "merchants": merchants,
    }


async def build_executive_cfo_report(
    db: AsyncSession,
    user: User,
    *,
    month: str | None = None,
) -> dict[str, Any]:
    """Assemble a print-ready Executive CFO Scorecard payload (for PDF print / export)."""
    today = date.today()
    if month and len(month) == 7 and "-" in month:
        y, mo = int(month[:4]), int(month[5:7])
    else:
        y, mo = today.year, today.month
    period_start = date(y, mo, 1)
    next_m = 1 if mo == 12 else mo + 1
    next_y = y + 1 if mo == 12 else y
    period_end = date(next_y, next_m, 1) - timedelta(days=1)

    categories = {
        c.id: c.name
        for c in (await db.scalars(select(Category).where(Category.user_id == user.id))).all()
    }
    txs = (
        await db.scalars(
            select(Transaction).where(
                Transaction.user_id == user.id,
                Transaction.is_transfer.is_(False),
                Transaction.parent_transaction_id.is_(None),
                Transaction.occurred_at >= period_start,
                Transaction.occurred_at <= period_end,
            )
        )
    ).all()

    inflow = Decimal("0.00")
    outflow = Decimal("0.00")
    cat_spend: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    merch_spend: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    for tx in txs:
        if tx.direction == "inflow":
            inflow += tx.base_amount
        else:
            outflow += tx.base_amount
            cname = categories.get(tx.category_id, "Uncategorized") if tx.category_id else "Uncategorized"
            cat_spend[cname] += tx.base_amount
            merch_spend[tx.merchant_clean] += tx.base_amount

    net = inflow - outflow
    savings_rate = round(float((net / inflow) * Decimal("100")), 1) if inflow > 0 else 0.0

    health = await compute_financial_health_profile(db, user)
    nw = await get_net_worth_overview(db, user)
    budgets = await get_budget_overview(db, user, target_month=f"{y:04d}-{mo:02d}")
    recurring = await get_recurring_overview(db, user)
    goals_rows = (
        await db.scalars(select(FinancialGoal).where(FinancialGoal.user_id == user.id))
    ).all()
    goals = [enrich_goal(g) for g in goals_rows]
    tax_summary = await build_tax_summary(db, user, year=y)

    return {
        "generated_at": today.isoformat(),
        "period": f"{y:04d}-{mo:02d}",
        "period_label": period_start.strftime("%B %Y"),
        "user": {
            "full_name": user.full_name,
            "email": user.email,
            "base_currency": user.base_currency,
        },
        "cash_flow": {
            "income": f"{inflow:.2f}",
            "expenses": f"{outflow:.2f}",
            "net": f"{net:.2f}",
            "savings_rate_pct": savings_rate,
            "transaction_count": len(txs),
        },
        "net_worth": {
            "assets": f"{nw.current_assets:.2f}",
            "liabilities": f"{nw.current_liabilities:.2f}",
            "net_worth": f"{nw.current_net_worth:.2f}",
        },
        "health_score": health["health_score"],
        "cash_flow_ratios": health["cash_flow_ratios"],
        "top_categories": [
            {
                "name": k,
                "amount": f"{v:.2f}",
                "share_pct": round(float((v / outflow) * Decimal("100")), 1) if outflow > 0 else 0.0,
            }
            for k, v in sorted(cat_spend.items(), key=lambda x: x[1], reverse=True)[:6]
        ],
        "top_merchants": [
            {"merchant": k, "amount": f"{v:.2f}"}
            for k, v in sorted(merch_spend.items(), key=lambda x: x[1], reverse=True)[:6]
        ],
        "budgets_summary": {
            "total_budgeted": f"{budgets.total_budgeted:.2f}",
            "total_spent": f"{budgets.total_spent:.2f}",
            "over_budget_count": sum(1 for b in budgets.budgets if b.status == "over_budget"),
        },
        "recurring_monthly_burn": f"{recurring.monthly_recurring_expenses:.2f}",
        "goals": [
            {
                "name": g.name,
                "current": f"{g.current_amount:.2f}",
                "target": f"{g.target_amount:.2f}",
                "progress_pct": g.progress_pct,
            }
            for g in goals[:5]
        ],
        "tax_ie": {
            "ytd_gel_turnover": tax_summary["ytd_gel_turnover"],
            "ytd_tax_gel": tax_summary["ytd_tax_gel"],
            "threshold_pct": tax_summary["threshold_pct"],
            "unpaid_tax_reserve_gel": tax_summary["unpaid_tax_reserve_gel"],
        },
    }
