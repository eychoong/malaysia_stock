"""
Alternative & Forward-Looking Data — Metrics 19–21.

These are best-effort metrics extracted from Bursa quarterly PDF announcements.
Values are NULL when the company does not report the underlying KPI.

Metrics:
    19. High_Freq_KPI_Beat       — Did the company beat its own guided KPI? (bool, best-effort)
    20. Backlog_YoY_Growth       — Order book / backlog YoY growth (construction, O&G, tech)
    21. Peer_Earnings_Sentiment  — Average beat rate of sector peers this quarter
"""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from malaysia_stock.models.base import Base


class ForwardLooking(Base):
    """Per-ticker, per-quarter snapshot of forward-looking / alternative metrics."""

    __tablename__ = "forward_looking"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticker_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tickers.id", ondelete="CASCADE"), nullable=False
    )
    as_of_date: Mapped[date] = mapped_column(Date, nullable=False)

    # Metric 19: Did company beat its own KPI guidance? NULL = not parseable
    high_freq_kpi_beat: Mapped[bool | None] = mapped_column(Boolean)
    # Metric 20: Backlog/order book YoY growth (decimal). NULL = company doesn't report
    backlog_yoy_growth: Mapped[float | None] = mapped_column(Numeric(10, 6))
    # Metric 21: Sector peer average beat rate (0–1). Computed from EarningSurprise table.
    peer_earnings_sentiment: Mapped[float | None] = mapped_column(Numeric(5, 4))

    # Audit: source PDF information
    pdf_source_url: Mapped[str | None] = mapped_column(Text)
    pdf_announcement_id: Mapped[str | None] = mapped_column(String(100))
    # Extracted text snippet for traceability
    backlog_raw_text: Mapped[str | None] = mapped_column(Text)
    kpi_raw_text: Mapped[str | None] = mapped_column(Text)
    # Peers used for metric 21 (comma-separated symbols)
    peer_symbols_used: Mapped[str | None] = mapped_column(String(500))

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint("ticker_id", "as_of_date", name="uq_forward_looking_ticker_date"),
    )

    def __repr__(self) -> str:
        return (
            f"<ForwardLooking ticker_id={self.ticker_id} "
            f"date={self.as_of_date} backlog={self.backlog_yoy_growth}>"
        )
