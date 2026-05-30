"""
Fundamentals Parser — Metrics 10–14.

Transforms raw yfinance extractor output into Fundamental model row dicts
suitable for database upsert.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from malaysia_stock.utils.logging import get_logger

logger = get_logger(__name__)


def parse_fundamentals(
    raw: dict,
    ticker_id: int,
) -> dict | None:
    """
    Convert raw YFinanceExtractor output into a Fundamental model dict.

    Args:
        raw:       Output dict from YFinanceExtractor.fetch()
        ticker_id: Database FK to tickers table

    Returns:
        Dict ready for DB upsert, or None if data is insufficient.
    """
    if not raw:
        return None

    as_of_date = raw.get("as_of_date")
    if not isinstance(as_of_date, date):
        logger.warning("missing_as_of_date", raw_keys=list(raw.keys()))
        return None

    # Require at least one meaningful metric to be non-null
    metric_keys = [
        "rev_yoy_growth", "net_income_yoy_growth",
        "gross_margin_delta_qoq", "operating_margin_delta_qoq", "fcf_yield",
    ]
    if all(raw.get(k) is None for k in metric_keys):
        logger.warning("all_metrics_null", ticker_id=ticker_id)
        return None

    return {
        "ticker_id": ticker_id,
        "as_of_date": as_of_date,
        "rev_yoy_growth": raw.get("rev_yoy_growth"),
        "net_income_yoy_growth": raw.get("net_income_yoy_growth"),
        "gross_margin_delta_qoq": raw.get("gross_margin_delta_qoq"),
        "operating_margin_delta_qoq": raw.get("operating_margin_delta_qoq"),
        "fcf_yield": raw.get("fcf_yield"),
        # Raw underlying data
        "revenue_current": raw.get("revenue_current"),
        "revenue_yoy": raw.get("revenue_yoy"),
        "net_income_current": raw.get("net_income_current"),
        "net_income_yoy": raw.get("net_income_yoy"),
        "gross_margin_current": raw.get("gross_margin_current"),
        "gross_margin_prior": raw.get("gross_margin_prior"),
        "op_margin_current": raw.get("op_margin_current"),
        "op_margin_prior": raw.get("op_margin_prior"),
        "free_cash_flow_ttm": raw.get("free_cash_flow_ttm"),
        "market_cap": raw.get("market_cap"),
        "data_source": raw.get("data_source", "yfinance"),
    }
