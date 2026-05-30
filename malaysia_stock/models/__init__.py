"""
malaysia_stock.models — re-exports all ORM models for convenience.

Usage:
    from malaysia_stock.models import Ticker, Fundamental, EarningSurprise, ...
    from malaysia_stock.models import Base
    from malaysia_stock.models import create_all
"""
from malaysia_stock.models.base import Base
from malaysia_stock.models.ticker import Ticker
from malaysia_stock.models.earning_surprises import EarningSurprise
from malaysia_stock.models.money_flow import MoneyFlow
from malaysia_stock.models.fundamentals import Fundamental
from malaysia_stock.models.valuation import Valuation
from malaysia_stock.models.forward_looking import ForwardLooking


def create_all(engine=None) -> None:
    """Create all tables in the database. Pass engine or uses default."""
    from malaysia_stock.utils.db import get_engine
    target_engine = engine or get_engine()
    Base.metadata.create_all(target_engine)


__all__ = [
    "Base",
    "Ticker",
    "EarningSurprise",
    "MoneyFlow",
    "Fundamental",
    "Valuation",
    "ForwardLooking",
    "create_all",
]
