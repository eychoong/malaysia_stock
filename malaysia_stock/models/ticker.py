"""
Ticker master table.
All metric tables reference this via ticker_id FK.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Integer, Numeric, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from malaysia_stock.models.base import Base


class Ticker(Base):
    """Master record for each Bursa Malaysia listed company."""

    __tablename__ = "tickers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str | None] = mapped_column(String(255))
    sector: Mapped[str | None] = mapped_column(String(100))
    bursa_code: Mapped[str | None] = mapped_column(String(10))  # e.g. "1155"
    market_cap: Mapped[float | None] = mapped_column(Numeric(20, 2))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (UniqueConstraint("symbol", name="uq_tickers_symbol"),)

    def __repr__(self) -> str:
        return f"<Ticker {self.symbol} — {self.name}>"
