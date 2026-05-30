"""
Money Flow & Positioning — Metrics 6–9.

Metrics:
    6. Inst_Net_Flow         — EPF/PNB/Institutional net MYR flow (buys - sells)
    7. Inst_Flow_to_MktCap  — Institutional net flow as % of market cap
    8. Insider_Net_Trading  — Director/insider net MYR trading (buys - sells)
    9. Options_IV_Rank      — Structured warrant implied volatility rank (0–1 percentile)
"""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from malaysia_stock.models.base import Base


class MoneyFlow(Base):
    """Per-ticker, per-period snapshot of money flow and positioning metrics."""

    __tablename__ = "money_flow"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticker_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tickers.id", ondelete="CASCADE"), nullable=False
    )
    as_of_date: Mapped[date] = mapped_column(Date, nullable=False)

    # Metric 6: Net institutional MYR flow over the period (positive = net buy)
    inst_net_flow: Mapped[float | None] = mapped_column(Numeric(20, 2))
    # Metric 7: Institutional net flow as fraction of market cap
    inst_flow_to_mktcap: Mapped[float | None] = mapped_column(Numeric(10, 6))
    # Metric 8: Insider/director net MYR trading (positive = net buy)
    insider_net_trading: Mapped[float | None] = mapped_column(Numeric(20, 2))
    # Metric 9: Warrant IV rank (0–1; 1 = highest IV percentile over 52 weeks)
    options_iv_rank: Mapped[float | None] = mapped_column(Numeric(5, 4))

    # Audit
    # Raw number of announcements parsed for metrics 6–8
    announcement_count: Mapped[int | None] = mapped_column(Integer)
    # Comma-separated Bursa announcement IDs used
    announcement_ids: Mapped[str | None] = mapped_column(Text)
    # Warrant ticker used for IV (e.g. "MAYBANK-CX")
    warrant_ticker: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint("ticker_id", "as_of_date", name="uq_money_flow_ticker_date"),
    )

    def __repr__(self) -> str:
        return (
            f"<MoneyFlow ticker_id={self.ticker_id} "
            f"date={self.as_of_date} inst_net={self.inst_net_flow}>"
        )
