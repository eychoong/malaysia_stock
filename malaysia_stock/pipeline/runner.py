"""
Pipeline Runner — Orchestrates all extractors, parsers, and DB writes.

Each run_*() function corresponds to one Airflow DAG task.
They can also be called directly from run_pipeline.py (CLI).

Execution order:
    1. run_fundamentals()    — Phase 1 (yfinance, stable)
    2. run_valuation()       — Phase 2 (requires fundamentals for peer PE)
    3. run_surprises()       — Phase 3 (FMP primary, KLSE fallback)
    4. run_money_flow()      — Phase 4 (Playwright + PDF, complex)
    5. run_forward_looking() — Phase 5 (PDF keyword extraction, best-effort)
"""
from __future__ import annotations

import yaml
from pathlib import Path
from typing import Any

from malaysia_stock import config
from malaysia_stock.models import (
    Ticker, EarningSurprise, MoneyFlow, Fundamental, Valuation, ForwardLooking
)
from malaysia_stock.parsers.fundamentals_parser import parse_fundamentals
from malaysia_stock.parsers.surprises_parser import parse_surprises
from malaysia_stock.parsers.valuation_parser import parse_valuation, build_peer_pe_map
from malaysia_stock.parsers.money_flow_parser import parse_money_flow
from malaysia_stock.parsers.pdf_parser import parse_forward_looking, compute_backlog_yoy
from malaysia_stock.scrapers.yfinance_extractor import YFinanceExtractor
from malaysia_stock.scrapers.fmp_extractor import FMPExtractor
from malaysia_stock.scrapers.klse_extractor import KLSEExtractor
from malaysia_stock.scrapers.bursa_extractor import BursaExtractor
from malaysia_stock.scrapers.warrant_extractor import WarrantIVExtractor
from malaysia_stock.scrapers.pdf_extractor import PDFExtractor
from malaysia_stock.utils.db import get_session, upsert
from malaysia_stock.utils.logging import get_logger, configure_logging

logger = get_logger(__name__)


# ---------------------------------------------------------------------------
# Ticker loading
# ---------------------------------------------------------------------------

def load_tickers(tickers_file: Path | None = None) -> list[dict]:
    """
    Load ticker list from tickers.yaml.
    Returns list of dicts: {symbol, name, sector, code}
    """
    path = tickers_file or config.TICKERS_FILE
    with open(path) as f:
        data = yaml.safe_load(f)
    return data.get("tickers", [])


def ensure_tickers_in_db(ticker_configs: list[dict]) -> dict[str, int]:
    """
    Upsert all tickers from config into the tickers table.
    Returns {symbol: ticker_id} mapping.
    """
    symbol_to_id = {}
    with get_session() as session:
        for tc in ticker_configs:
            symbol = tc["symbol"]
            existing = session.query(Ticker).filter_by(symbol=symbol).first()
            if existing:
                symbol_to_id[symbol] = existing.id
            else:
                ticker = Ticker(
                    symbol=symbol,
                    name=tc.get("name"),
                    sector=tc.get("sector"),
                    bursa_code=tc.get("code"),
                )
                session.add(ticker)
                session.flush()
                symbol_to_id[symbol] = ticker.id
    logger.info("tickers_synced", count=len(symbol_to_id))
    return symbol_to_id


# ---------------------------------------------------------------------------
# Phase 1: Fundamentals
# ---------------------------------------------------------------------------

def run_fundamentals(tickers_file: Path | None = None) -> dict[str, Any]:
    """
    Extract and store fundamental trend metrics (10–14) for all tickers.
    Also captures raw yfinance data needed by valuation phase.

    Returns raw yfinance data keyed by symbol (for valuation phase reuse).
    """
    logger.info("run_fundamentals_start")
    ticker_configs = load_tickers(tickers_file)
    symbol_to_id = ensure_tickers_in_db(ticker_configs)

    extractor = YFinanceExtractor()
    raw_cache = {}  # symbol → raw yfinance dict (reused by valuation phase)
    rows = []

    for tc in ticker_configs:
        symbol = tc["symbol"]
        ticker_id = symbol_to_id.get(symbol)
        if not ticker_id:
            continue

        raw = extractor.fetch(symbol)
        raw_cache[symbol] = raw

        row = parse_fundamentals(raw, ticker_id)
        if row:
            rows.append(row)
            logger.info("fundamental_row_ready", symbol=symbol, date=str(row["as_of_date"]))
        else:
            logger.warning("fundamental_row_skipped", symbol=symbol)

    # Batch upsert
    with get_session() as session:
        count = upsert(session, Fundamental, rows)
    logger.info("fundamentals_upserted", rows=count)
    return raw_cache


# ---------------------------------------------------------------------------
# Phase 2: Valuation
# ---------------------------------------------------------------------------

def run_valuation(
    yfinance_cache: dict[str, Any] | None = None,
    tickers_file: Path | None = None,
) -> None:
    """
    Compute and store valuation metrics (15–18) for all tickers.
    Uses peer PE grouping by sector from tickers.yaml.

    Args:
        yfinance_cache: If provided (from run_fundamentals), avoids re-fetching.
    """
    logger.info("run_valuation_start")
    ticker_configs = load_tickers(tickers_file)
    symbol_to_id = ensure_tickers_in_db(ticker_configs)
    sector_map = {tc["symbol"]: tc.get("sector", "Unknown") for tc in ticker_configs}

    # Fetch/reuse yfinance data
    if yfinance_cache is None:
        extractor = YFinanceExtractor()
        yfinance_cache = {tc["symbol"]: extractor.fetch(tc["symbol"]) for tc in ticker_configs}

    # Fetch FMP data (for forward PE estimates)
    fmp_extractor = FMPExtractor()
    fmp_cache = {}
    for tc in ticker_configs:
        fmp_cache[tc["symbol"]] = fmp_extractor.fetch(tc["symbol"])

    # Build peer PE map: {sector: ([pe_values], [symbols])}
    peer_pe_map = build_peer_pe_map(yfinance_cache, sector_map)

    rows = []
    for tc in ticker_configs:
        symbol = tc["symbol"]
        ticker_id = symbol_to_id.get(symbol)
        if not ticker_id:
            continue

        sector = tc.get("sector", "Unknown")
        all_peer_pes, all_peer_symbols = peer_pe_map.get(sector, ([], []))

        # Exclude self from peer comparison
        self_idx_list = [i for i, s in enumerate(all_peer_symbols) if s == symbol]
        peer_pes = [p for i, p in enumerate(all_peer_pes) if i not in self_idx_list]
        peer_syms = [s for i, s in enumerate(all_peer_symbols) if i not in self_idx_list]

        row = parse_valuation(
            yfinance_raw=yfinance_cache.get(symbol, {}),
            fmp_raw=fmp_cache.get(symbol, {}),
            ticker_id=ticker_id,
            symbol=symbol,
            sector=sector,
            peer_pe_values=peer_pes,
            peer_symbols=peer_syms,
        )
        if row:
            rows.append(row)

    with get_session() as session:
        count = upsert(session, Valuation, rows)
    logger.info("valuation_upserted", rows=count)


# ---------------------------------------------------------------------------
# Phase 3: Earning Surprises
# ---------------------------------------------------------------------------

def run_surprises(tickers_file: Path | None = None) -> None:
    """
    Extract and store earning surprise metrics (1–5).
    Uses FMP as primary, KLSE i3investor as fallback.
    """
    logger.info("run_surprises_start")
    ticker_configs = load_tickers(tickers_file)
    symbol_to_id = ensure_tickers_in_db(ticker_configs)

    fmp = FMPExtractor()
    klse = KLSEExtractor()
    rows = []

    for tc in ticker_configs:
        symbol = tc["symbol"]
        code = tc.get("code", symbol.replace(".KL", ""))
        ticker_id = symbol_to_id.get(symbol)
        if not ticker_id:
            continue

        # Primary: FMP
        raw = fmp.fetch(symbol)

        # Fallback: KLSE i3investor
        if not raw or raw.get("quarters_used", 0) < 4:
            logger.info("fmp_insufficient_falling_back_to_klse", symbol=symbol)
            raw = klse.fetch(symbol, bursa_code=code)

        row = parse_surprises(raw, ticker_id)
        if row:
            rows.append(row)
        else:
            logger.warning("surprises_row_skipped", symbol=symbol)

    with get_session() as session:
        count = upsert(session, EarningSurprise, rows)
    logger.info("surprises_upserted", rows=count)


# ---------------------------------------------------------------------------
# Phase 4: Money Flow
# ---------------------------------------------------------------------------

def run_money_flow(tickers_file: Path | None = None, days_lookback: int = 90) -> None:
    """
    Extract and store money flow metrics (6–9).
    Uses Playwright for Bursa announcements + warrant IV scraping.
    This is the slowest phase due to browser automation.
    """
    logger.info("run_money_flow_start", days_lookback=days_lookback)
    ticker_configs = load_tickers(tickers_file)
    symbol_to_id = ensure_tickers_in_db(ticker_configs)

    bursa_ext = BursaExtractor()
    warrant_ext = WarrantIVExtractor()
    rows = []

    for tc in ticker_configs:
        symbol = tc["symbol"]
        code = tc.get("code", symbol.replace(".KL", ""))
        ticker_id = symbol_to_id.get(symbol)
        if not ticker_id:
            continue

        # Get current market cap from DB (populated by fundamentals phase)
        market_cap = _get_market_cap(symbol)

        try:
            bursa_raw = bursa_ext.fetch(symbol, bursa_code=code, market_cap=market_cap,
                                        days_lookback=days_lookback)
        except Exception as exc:
            logger.error("bursa_fetch_failed", symbol=symbol, error=str(exc))
            bursa_raw = {}

        try:
            warrant_raw = warrant_ext.fetch(symbol, bursa_code=code)
        except Exception as exc:
            logger.warning("warrant_fetch_failed", symbol=symbol, error=str(exc))
            warrant_raw = {}

        row = parse_money_flow(bursa_raw, warrant_raw, ticker_id)
        if row:
            rows.append(row)
        else:
            logger.warning("money_flow_row_skipped", symbol=symbol)

    with get_session() as session:
        count = upsert(session, MoneyFlow, rows)
    logger.info("money_flow_upserted", rows=count)


# ---------------------------------------------------------------------------
# Phase 5: Forward-Looking
# ---------------------------------------------------------------------------

def run_forward_looking(tickers_file: Path | None = None) -> None:
    """
    Extract and store forward-looking metrics (19–21) from Bursa quarterly PDFs.
    Best-effort: returns NULL for metrics not found in PDFs.
    """
    logger.info("run_forward_looking_start")
    ticker_configs = load_tickers(tickers_file)
    symbol_to_id = ensure_tickers_in_db(ticker_configs)
    sector_map = {tc["symbol"]: tc.get("sector", "Unknown") for tc in ticker_configs}

    bursa_ext = BursaExtractor()
    pdf_ext = PDFExtractor()
    rows = []

    for tc in ticker_configs:
        symbol = tc["symbol"]
        code = tc.get("code", symbol.replace(".KL", ""))
        ticker_id = symbol_to_id.get(symbol)
        if not ticker_id:
            continue

        # Fetch quarterly report PDF URL from Bursa (announcement type = quarterly-report)
        pdf_url = _get_latest_quarterly_report_url(symbol, code, bursa_ext)

        pdf_raw = {}
        if pdf_url:
            try:
                pdf_raw = pdf_ext.parse_quarterly_report(pdf_url, symbol)
            except Exception as exc:
                logger.error("quarterly_pdf_parse_failed", symbol=symbol, error=str(exc))

        # Metric 21: Peer earnings sentiment from DB
        sector = tc.get("sector", "Unknown")
        peer_syms = [t["symbol"] for t in ticker_configs
                     if t.get("sector") == sector and t["symbol"] != symbol]
        peer_beat_rates = _get_peer_beat_rates(peer_syms)

        row = parse_forward_looking(
            pdf_raw=pdf_raw,
            peer_beat_rates=peer_beat_rates,
            peer_symbols=peer_syms,
            ticker_id=ticker_id,
            quarterly_report_url=pdf_url or "",
        )

        if row:
            # Compute backlog YoY growth
            current_backlog = row.pop("_backlog_current_value", None)
            if current_backlog is not None:
                prior_backlog = _get_prior_backlog(ticker_id)
                row["backlog_yoy_growth"] = compute_backlog_yoy(current_backlog, prior_backlog)
            rows.append(row)

    with get_session() as session:
        count = upsert(session, ForwardLooking, rows)
    logger.info("forward_looking_upserted", rows=count)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_market_cap(symbol: str) -> float | None:
    """Query the latest market cap from the fundamentals table."""
    from sqlalchemy import text
    try:
        with get_session() as session:
            result = session.execute(
                text("""
                    SELECT f.market_cap
                    FROM fundamentals f
                    JOIN tickers t ON f.ticker_id = t.id
                    WHERE t.symbol = :symbol
                    ORDER BY f.as_of_date DESC
                    LIMIT 1
                """),
                {"symbol": symbol},
            ).fetchone()
            return float(result[0]) if result and result[0] else None
    except Exception:
        return None


def _get_peer_beat_rates(peer_symbols: list[str]) -> list[float]:
    """Query latest rev_beat_rate_8q for peer symbols from DB."""
    from sqlalchemy import text
    if not peer_symbols:
        return []
    try:
        with get_session() as session:
            placeholders = ", ".join(f":sym{i}" for i in range(len(peer_symbols)))
            params = {f"sym{i}": s for i, s in enumerate(peer_symbols)}
            result = session.execute(
                text(f"""
                    SELECT DISTINCT ON (t.symbol) es.rev_beat_rate_8q
                    FROM earning_surprises es
                    JOIN tickers t ON es.ticker_id = t.id
                    WHERE t.symbol IN ({placeholders})
                    AND es.rev_beat_rate_8q IS NOT NULL
                    ORDER BY t.symbol, es.as_of_date DESC
                """),
                params,
            ).fetchall()
            return [float(row[0]) for row in result]
    except Exception:
        return []


def _get_prior_backlog(ticker_id: int) -> float | None:
    """Get backlog value from approximately 1 year ago for YoY comparison."""
    from sqlalchemy import text
    from datetime import date, timedelta
    one_year_ago = date.today() - timedelta(days=365)
    try:
        with get_session() as session:
            result = session.execute(
                text("""
                    SELECT backlog_raw_text
                    FROM forward_looking
                    WHERE ticker_id = :tid
                    AND as_of_date BETWEEN :start AND :end
                    ORDER BY as_of_date DESC
                    LIMIT 1
                """),
                {
                    "tid": ticker_id,
                    "start": one_year_ago - timedelta(days=45),
                    "end": one_year_ago + timedelta(days=45),
                },
            ).fetchone()
            # Prior value is stored as raw text — would need re-parsing
            # For now, return None (backlog YoY requires two cycles of data)
            return None
    except Exception:
        return None


def _get_latest_quarterly_report_url(
    symbol: str,
    code: str,
    bursa_ext: BursaExtractor,
) -> str | None:
    """
    Attempt to find the latest quarterly report PDF URL for a ticker.
    This is a simplified sync stub — a full implementation would use
    the Playwright scraper to search for 'quarterly-report' announcements.
    """
    # TODO: Implement Playwright search for quarterly report announcements
    # For now, return None (PDF parsing requires identifying the right PDF URL first)
    logger.debug("quarterly_report_url_not_yet_implemented", symbol=symbol)
    return None
