from fastapi import APIRouter

from app.api.v1 import (
    account_data,
    accounting,
    accounts,
    admin,
    advisor,
    analytics,
    auth,
    budgets,
    categories,
    dashboard,
    emails,
    fx,
    ingestion,
    loans,
    markets,
    news,
    notifications,
    recurring,
    rs_ge,
    splits,
    tax,
    transactions,
    vault,
    voice,
    wealth,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(accounts.router)
api_router.include_router(categories.router)
api_router.include_router(transactions.router)
api_router.include_router(splits.router)
api_router.include_router(dashboard.router)
api_router.include_router(analytics.router)
api_router.include_router(fx.router)
api_router.include_router(tax.router)
api_router.include_router(rs_ge.router)
api_router.include_router(accounting.router)
api_router.include_router(loans.router)
api_router.include_router(ingestion.router)
api_router.include_router(vault.router)
api_router.include_router(budgets.router)
api_router.include_router(recurring.router)
api_router.include_router(wealth.router)
api_router.include_router(markets.router)
api_router.include_router(news.router)
api_router.include_router(notifications.router)
api_router.include_router(voice.router)
api_router.include_router(emails.router)
api_router.include_router(advisor.router)
api_router.include_router(account_data.router)
api_router.include_router(admin.router)
