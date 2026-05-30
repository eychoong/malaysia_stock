"""
PDF Parser — Forward-Looking Metrics 19–21.

Wraps PDFExtractor quarterly report parsing and computes
metric 21 (Peer_Earnings_Sentiment) from the EarningSurprise table.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from malaysia_stock.utils.logging import get_logger

logger = get_logger(__name__)


def parse_forward_looking(
    pdf_raw: dict,
    peer_beat_rates: list[float],
    peer_symbols: list[str],
    ticker_id: int,
    quarterly_report_url: str = "",
) -> dict | None:
    """
    Build a ForwardLooking model row dict.

    Args:
        pdf_raw:            Output from PDFExtractor.parse_quarterly_report()
        peer_beat_rates:    List of rev_beat_rate_8q values from sector peers
                            (queried from earning_surprises table)
        peer_symbols:       Corresponding symbols for audit
        ticker_id:          DB FK
        quarterly_report_url: URL of the Bursa quarterly report PDF

    Returns:
        Dict ready for upsert, or None if all inputs are empty.
    """
    if not pdf_raw and not peer_beat_rates:
        return None

    # Metric 21: Peer earnings sentiment = average peer rev beat rate
    peer_sentiment = None
    if peer_beat_rates:
        valid = [r for r in peer_beat_rates if r is not None]
        if valid:
            peer_sentiment = round(sum(valid) / len(valid), 4)

    # Backlog YoY growth requires two data points (current vs prior year)
    # We store the raw MYR value here; YoY computation requires a prior snapshot
    # The runner computes YoY by comparing to the previous year's stored value
    backlog_value = pdf_raw.get("backlog_value_myr") if pdf_raw else None
    backlog_raw_text = pdf_raw.get("backlog_raw_text") if pdf_raw else None

    kpi_beat = pdf_raw.get("kpi_beat") if pdf_raw else None
    kpi_raw_text = pdf_raw.get("kpi_raw_text") if pdf_raw else None

    pdf_url = pdf_raw.get("pdf_url", quarterly_report_url) if pdf_raw else quarterly_report_url

    return {
        "ticker_id": ticker_id,
        "as_of_date": date.today(),
        "high_freq_kpi_beat": kpi_beat,
        # NOTE: backlog_yoy_growth is computed in runner.py by comparing
        # backlog_value_myr to the prior-year quarter's stored value.
        # Here we store the raw value temporarily in the backlog_raw_text
        # and the runner performs the YoY computation before upsert.
        "backlog_yoy_growth": None,  # Set by runner after YoY comparison
        "peer_earnings_sentiment": peer_sentiment,
        "pdf_source_url": pdf_url,
        "backlog_raw_text": backlog_raw_text,
        "kpi_raw_text": kpi_raw_text,
        "peer_symbols_used": ",".join(peer_symbols),
        # Internal — consumed by runner for YoY computation, not stored
        "_backlog_current_value": backlog_value,
    }


def compute_backlog_yoy(current_value: float, prior_value: float | None) -> float | None:
    """
    Compute backlog YoY growth: (current - prior) / |prior|.
    Returns None if prior value is unavailable or zero.
    """
    if prior_value is None or prior_value == 0 or current_value is None:
        return None
    return round((current_value - prior_value) / abs(prior_value), 6)
