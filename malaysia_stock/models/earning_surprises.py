"""
Earning Surprises — Metrics 1–5.

Metrics:
    1. Rev_Beat_Rate_8Q       — Revenue beat rate over last 8 quarters (0.0–1.0)
    2. EPS_Beat_Rate_8Q       — EPS beat rate over last 8 quarters (0.0–1.0)
    3. Avg_Rev_Surprise_Pct   — Average % revenue surprise (positive = beat)
    4. Avg_EPS_Surprise_Pct   — Average % EPS surprise
    5. Consecutive_Beats      — Current consecutive quarters where BOTH rev & EPS beat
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


class EarningSurprise(Base):
    """Per-ticker, per-quarter snapshot of earning surprise metrics."""

    __tablename__ = "earning_surprises"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticker_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tickers.id", ondelete="CASCADE"), nullable=False
    )
    # Quarter end date — the "as of" anchor for this snapshot
    as_of_date: Mapped[date] = mapped_column(Date, nullable=False)

    # Metric 1: Revenue beat rate (last 8 quarters)
    rev_beat_rate_8q: Mapped[float | None] = mapped_column(Numeric(5, 4))
    # Metric 2: EPS beat rate (last 8 quarters)
    eps_beat_rate_8q: Mapped[float | None] = mapped_column(Numeric(5, 4))
    # Metric 3: Average revenue surprise %
    avg_rev_surprise_pct: Mapped[float | None] = mapped_column(Numeric(10, 4))
    # Metric 4: Average EPS surprise %
    avg_eps_surprise_pct: Mapped[float | None] = mapped_column(Numeric(10, 4))
    # Metric 5: Consecutive beats (both revenue AND EPS in same quarter)
    consecutive_beats: Mapped[int | None] = mapped_column(Integer)

    # Audit
    source: Mapped[str | None] = mapped_column(String(50))  # 'fmp' | 'klse_screener'
    quarters_used: Mapped[int | None] = mapped_column(Integer)  # actual N used (may be < 8)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint("ticker_id", "as_of_date", name="uq_earning_surprises_ticker_date"),
    )

    def __repr__(self) -> str:
        return (
            f"<EarningSurprise ticker_id={self.ticker_id} "
            f"date={self.as_of_date} rev_beat={self.rev_beat_rate_8q}>"
        )
