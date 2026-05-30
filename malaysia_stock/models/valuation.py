"""
Valuation Safety Margin — Metrics 15–18.

Metrics:
    15. Forward_PE_vs_Peers    — Z-score of forward PE vs. same-sector peers
    16. Forward_PE_Discount    — % discount of stock forward PE vs. sector median PE
    17. Forward_PS             — Price-to-Sales ratio (market cap / TTM revenue)
    18. PEG_Ratio              — Trailing PE / 5-year EPS CAGR
"""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from malaysia_stock.models.base import Base


class Valuation(Base):
    """Per-ticker, per-quarter snapshot of valuation safety margin metrics."""

    __tablename__ = "valuation"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticker_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tickers.id", ondelete="CASCADE"), nullable=False
    )
    as_of_date: Mapped[date] = mapped_column(Date, nullable=False)

    # Metric 15: Forward PE z-score vs. sector peers (negative = cheaper than peers)
    forward_pe_vs_peers: Mapped[float | None] = mapped_column(Numeric(10, 4))
    # Metric 16: % discount of this stock's forward PE vs. sector median (positive = discount)
    forward_pe_discount: Mapped[float | None] = mapped_column(Numeric(10, 4))
    # Metric 17: Price-to-Sales (TTM)
    forward_ps: Mapped[float | None] = mapped_column(Numeric(10, 4))
    # Metric 18: PEG ratio (trailing P/E / 5yr EPS growth rate)
    peg_ratio: Mapped[float | None] = mapped_column(Numeric(10, 4))

    # Underlying components (for recomputation / transparency)
    forward_pe_this: Mapped[float | None] = mapped_column(Numeric(10, 4))
    sector_median_pe: Mapped[float | None] = mapped_column(Numeric(10, 4))
    sector_pe_stddev: Mapped[float | None] = mapped_column(Numeric(10, 4))
    trailing_pe: Mapped[float | None] = mapped_column(Numeric(10, 4))
    eps_growth_5yr: Mapped[float | None] = mapped_column(Numeric(10, 6))
    price_to_sales: Mapped[float | None] = mapped_column(Numeric(10, 4))
    # Peers used for sector comparison (comma-separated symbols)
    peer_symbols_used: Mapped[str | None] = mapped_column(String(500))

    data_source: Mapped[str | None] = mapped_column(String(50))  # 'yfinance+fmp'
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint("ticker_id", "as_of_date", name="uq_valuation_ticker_date"),
    )

    def __repr__(self) -> str:
        return (
            f"<Valuation ticker_id={self.ticker_id} "
            f"date={self.as_of_date} fwd_pe_z={self.forward_pe_vs_peers}>"
        )
