"""
Surprises Parser — Metrics 1–5.

Transforms raw FMPExtractor or KLSEExtractor output into
EarningSurprise model row dicts.
"""
from __future__ import annotations

from datetime import date

from malaysia_stock.utils.logging import get_logger

logger = get_logger(__name__)


def parse_surprises(raw: dict, ticker_id: int) -> dict | None:
    """
    Convert raw extractor output into an EarningSurprise model dict.

    Works with both FMPExtractor (true beat rates) and
    KLSEExtractor (proxy YoY beat rates).

    Args:
        raw:       Output from FMPExtractor.fetch() or KLSEExtractor.fetch()
        ticker_id: FK to tickers table

    Returns:
        Dict ready for upsert, or None on insufficient data.
    """
    if not raw:
        return None

    as_of_date = raw.get("as_of_date")
    if not isinstance(as_of_date, date):
        logger.warning("missing_as_of_date", raw_keys=list(raw.keys()))
        return None

    # Need at least one rate
    if raw.get("rev_beat_rate_8q") is None and raw.get("eps_beat_rate_8q") is None:
        logger.warning("no_beat_rates", ticker_id=ticker_id)
        return None

    return {
        "ticker_id": ticker_id,
        "as_of_date": as_of_date,
        "rev_beat_rate_8q": raw.get("rev_beat_rate_8q"),
        "eps_beat_rate_8q": raw.get("eps_beat_rate_8q"),
        "avg_rev_surprise_pct": raw.get("avg_rev_surprise_pct"),
        "avg_eps_surprise_pct": raw.get("avg_eps_surprise_pct"),
        "consecutive_beats": raw.get("consecutive_beats"),
        "source": raw.get("source", "unknown"),
        "quarters_used": raw.get("quarters_used"),
    }
