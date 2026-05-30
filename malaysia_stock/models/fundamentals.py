"""
Fundamental Trends — Metrics 10–14.

Metrics:
    10. Rev_YoY_Growth            — Revenue YoY growth (quarterly, Q vs Q-4)
    11. Net_Income_YoY_Growth     — Net income YoY growth (quarterly, Q vs Q-4)
    12. Gross_Margin_Delta_QoQ    — Change in gross margin vs. prior quarter (pp)
    13. Operating_Margin_Delta_QoQ — Change in operating margin vs. prior quarter (pp)
    14. FCF_Yield                 — Free cash flow (TTM) / Market cap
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


class Fundamental(Base):
    """Per-ticker, per-quarter snapshot of fundamental trend metrics."""

    __tablename__ = "fundamentals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticker_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tickers.id", ondelete="CASCADE"), nullable=False
    )
    # Quarter end date (period end of the most recent quarter used in computation)
    as_of_date: Mapped[date] = mapped_column(Date, nullable=False)

    # Metric 10: Revenue YoY growth (decimal; e.g. 0.12 = +12%)
    rev_yoy_growth: Mapped[float | None] = mapped_column(Numeric(10, 6))
    # Metric 11: Net income YoY growth (decimal)
    net_income_yoy_growth: Mapped[float | None] = mapped_column(Numeric(10, 6))
    # Metric 12: Gross margin change QoQ in percentage points (e.g. 0.5 = +0.5pp)
    gross_margin_delta_qoq: Mapped[float | None] = mapped_column(Numeric(10, 6))
    # Metric 13: Operating margin change QoQ in percentage points
    operating_margin_delta_qoq: Mapped[float | None] = mapped_column(Numeric(10, 6))
    # Metric 14: FCF yield (decimal; e.g. 0.035 = 3.5%)
    fcf_yield: Mapped[float | None] = mapped_column(Numeric(10, 6))

    # Raw underlying data (stored for auditability & recomputation)
    revenue_current: Mapped[float | None] = mapped_column(Numeric(20, 2))   # MYR
    revenue_yoy: Mapped[float | None] = mapped_column(Numeric(20, 2))       # Q-4 revenue
    net_income_current: Mapped[float | None] = mapped_column(Numeric(20, 2))
    net_income_yoy: Mapped[float | None] = mapped_column(Numeric(20, 2))
    gross_margin_current: Mapped[float | None] = mapped_column(Numeric(8, 6))
    gross_margin_prior: Mapped[float | None] = mapped_column(Numeric(8, 6))
    op_margin_current: Mapped[float | None] = mapped_column(Numeric(8, 6))
    op_margin_prior: Mapped[float | None] = mapped_column(Numeric(8, 6))
    free_cash_flow_ttm: Mapped[float | None] = mapped_column(Numeric(20, 2))
    market_cap: Mapped[float | None] = mapped_column(Numeric(20, 2))

    data_source: Mapped[str | None] = mapped_column(String(50))  # 'yfinance'
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint("ticker_id", "as_of_date", name="uq_fundamentals_ticker_date"),
    )

    def __repr__(self) -> str:
        return (
            f"<Fundamental ticker_id={self.ticker_id} "
            f"date={self.as_of_date} rev_yoy={self.rev_yoy_growth}>"
        )
