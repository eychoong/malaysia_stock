"""
Valuation Parser — Metrics 15–18.

Computes valuation metrics requiring cross-ticker peer data:
    15. Forward_PE_vs_Peers  — Z-score of forward PE vs same-sector peers
    16. Forward_PE_Discount  — % discount vs sector median
    17. Forward_PS           — Price-to-Sales (from yfinance raw data)
    18. PEG_Ratio            — from yfinance raw data

This parser is called AFTER fundamentals have been computed for all tickers,
so it can query the DB for peer forward PE values.
"""
from __future__ import annotations

import statistics
from datetime import date
from typing import Any

from malaysia_stock.utils.logging import get_logger

logger = get_logger(__name__)


def parse_valuation(
    yfinance_raw: dict,
    fmp_raw: dict,
    ticker_id: int,
    symbol: str,
    sector: str,
    peer_pe_values: list[float],  # Forward PEs of same-sector peers
    peer_symbols: list[str],
) -> dict | None:
    """
    Compute valuation metrics for a single ticker.

    Args:
        yfinance_raw:    Output from YFinanceExtractor.fetch()
        fmp_raw:         Output from FMPExtractor.fetch() (may be empty)
        ticker_id:       DB FK
        symbol:          e.g. "1155.KL"
        sector:          e.g. "Finance"
        peer_pe_values:  List of forward PE values from peer tickers (same sector)
        peer_symbols:    Corresponding peer symbol list (for audit)

    Returns:
        Dict ready for upsert, or None on failure.
    """
    if not yfinance_raw:
        return None

    as_of_date = yfinance_raw.get("as_of_date")
    if not isinstance(as_of_date, date):
        return None

    # ── Forward PE ─────────────────────────────────────────────────────
    # Prefer yfinance trailing PE as approximation when no forward estimate available
    trailing_pe = yfinance_raw.get("trailing_pe")
    forward_pe_this = _estimate_forward_pe(trailing_pe, yfinance_raw, fmp_raw)

    # ── Peer comparison (metrics 15, 16) ─────────────────────────────
    forward_pe_vs_peers = None
    forward_pe_discount = None
    sector_median_pe = None
    sector_pe_stddev = None

    if peer_pe_values and forward_pe_this is not None:
        valid_peers = [p for p in peer_pe_values if p is not None and 0 < p < 500]
        if len(valid_peers) >= 2:
            sector_median_pe = statistics.median(valid_peers)
            sector_pe_stddev = statistics.stdev(valid_peers)

            # Z-score: negative = stock is cheaper than peers
            if sector_pe_stddev > 0:
                forward_pe_vs_peers = (forward_pe_this - sector_median_pe) / sector_pe_stddev
                forward_pe_vs_peers = round(forward_pe_vs_peers, 4)

            # % discount: positive = cheaper than median
            if sector_median_pe > 0:
                forward_pe_discount = (sector_median_pe - forward_pe_this) / sector_median_pe
                forward_pe_discount = round(forward_pe_discount, 4)

    return {
        "ticker_id": ticker_id,
        "as_of_date": as_of_date,
        "forward_pe_vs_peers": forward_pe_vs_peers,
        "forward_pe_discount": forward_pe_discount,
        "forward_ps": yfinance_raw.get("forward_ps"),
        "peg_ratio": yfinance_raw.get("peg_ratio"),
        # Underlying components
        "forward_pe_this": _to_float(forward_pe_this),
        "sector_median_pe": _to_float(sector_median_pe),
        "sector_pe_stddev": _to_float(sector_pe_stddev),
        "trailing_pe": _to_float(trailing_pe),
        "eps_growth_5yr": yfinance_raw.get("eps_growth_5yr"),
        "price_to_sales": yfinance_raw.get("price_to_sales"),
        "peer_symbols_used": ",".join(peer_symbols),
        "data_source": "yfinance+fmp",
    }


def _estimate_forward_pe(
    trailing_pe: float | None,
    yfinance_raw: dict,
    fmp_raw: dict,
) -> float | None:
    """
    Best-effort forward PE estimation:
    1. Use FMP forward EPS estimate if available → forward PE = price / forward EPS
    2. Fall back to yfinance trailing PE (adjusted by FMP EPS growth if available)
    3. Fall back to raw trailing PE
    """
    # Option 1: yfinance forwardPE from info (not always populated)
    forward_pe = yfinance_raw.get("forward_pe")
    if forward_pe is not None and 0 < forward_pe < 500:
        return float(forward_pe)

    # Option 2: trailing PE with growth adjustment (crude approximation)
    if trailing_pe is not None and trailing_pe > 0:
        eps_growth = yfinance_raw.get("eps_growth_5yr")
        if eps_growth and eps_growth > 0:
            # Forward PE ≈ Trailing PE / (1 + growth_rate)
            return float(trailing_pe) / (1 + float(eps_growth))
        return float(trailing_pe)

    return None


def _to_float(val: Any) -> float | None:
    if val is None:
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def build_peer_pe_map(
    ticker_yfinance_data: dict[str, dict],
    sector_map: dict[str, str],
) -> dict[str, tuple[list[float], list[str]]]:
    """
    Build a map from sector → (list of forward PEs, list of symbols)
    for all tickers in the current run.

    Args:
        ticker_yfinance_data: {symbol: yfinance_raw_dict}
        sector_map:           {symbol: sector}

    Returns:
        {sector: ([forward_pe_values], [peer_symbols])}
    """
    sector_to_pes: dict[str, list] = {}
    sector_to_symbols: dict[str, list] = {}

    for symbol, raw in ticker_yfinance_data.items():
        sector = sector_map.get(symbol, "Unknown")
        pe = _estimate_forward_pe(
            raw.get("trailing_pe"), raw, {}
        )
        if pe is not None:
            sector_to_pes.setdefault(sector, []).append(pe)
            sector_to_symbols.setdefault(sector, []).append(symbol)

    result = {}
    for sector in sector_to_pes:
        result[sector] = (sector_to_pes[sector], sector_to_symbols.get(sector, []))
    return result
