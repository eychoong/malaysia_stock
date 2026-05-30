"""
FMP Extractor — Metrics 1–5 (Earning Surprises) + partial inputs for 15, 16 (Forward PE).

Uses the Financial Modeling Prep free API (250 calls/day).
Endpoints:
    /api/v3/earnings-surprises/{symbol}   → Actual vs estimate per quarter
    /api/v3/analyst-estimates/{symbol}    → Forward revenue/EPS estimates

Computed:
    1.  rev_beat_rate_8q        Revenue beat rate over last 8 quarters
    2.  eps_beat_rate_8q        EPS beat rate over last 8 quarters
    3.  avg_rev_surprise_pct    Average % revenue surprise
    4.  avg_eps_surprise_pct    Average % EPS surprise
    5.  consecutive_beats       Current consecutive quarters both rev & EPS beat
    15. forward_pe_this         Forward PE for this ticker (for peer comparison)
"""
from __future__ import annotations

from datetime import date
from typing import Any

import pandas as pd

from malaysia_stock import config
from malaysia_stock.scrapers.base import BaseExtractor
from malaysia_stock.utils.logging import get_logger

logger = get_logger(__name__)


class FMPExtractor(BaseExtractor):
    """
    Extracts earning surprise metrics from the Financial Modeling Prep API.

    Note: FMP uses the full symbol including .KL for Malaysian stocks.
    Example: "1155.KL" → https://financialmodelingprep.com/api/v3/earnings-surprises/1155.KL
    """

    SOURCE_NAME = "fmp"
    BASE_URL = config.FMP_BASE_URL

    def __init__(self) -> None:
        super().__init__()
        self._api_key = config.FMP_API_KEY
        if not self._api_key:
            self.logger.warning("fmp_api_key_missing", msg="Set FMP_API_KEY in .env")

    def fetch(self, symbol: str, **kwargs: Any) -> dict:
        """
        Fetch earning surprise metrics for the given Bursa symbol.

        Args:
            symbol: e.g. "1155.KL"

        Returns:
            dict with earning_surprises model fields, or {} on failure.
        """
        self.logger.info("fetch_start", symbol=symbol)
        if not self._api_key:
            return {}

        surprises = self._fetch_surprises(symbol)
        estimates = self._fetch_estimates(symbol)

        if not surprises:
            self.logger.warning("no_surprise_data", symbol=symbol)
            return {}

        return self._compute_metrics(surprises, estimates, symbol)

    # ------------------------------------------------------------------
    # API calls
    # ------------------------------------------------------------------

    def _fetch_surprises(self, symbol: str) -> list[dict]:
        """GET /earnings-surprises/{symbol} — returns list of quarterly surprise records."""
        url = f"{self.BASE_URL}/earnings-surprises/{symbol}"
        try:
            data = self.get_json(url, params={"apikey": self._api_key})
            if isinstance(data, list):
                return data
            self.logger.warning("unexpected_response", symbol=symbol, url=url, data=str(data)[:200])
            return []
        except Exception as exc:
            self.logger.error("surprises_fetch_failed", symbol=symbol, error=str(exc))
            return []

    def _fetch_estimates(self, symbol: str) -> list[dict]:
        """GET /analyst-estimates/{symbol} — returns revenue/EPS forward estimates."""
        url = f"{self.BASE_URL}/analyst-estimates/{symbol}"
        try:
            data = self.get_json(url, params={"apikey": self._api_key, "period": "quarter"})
            if isinstance(data, list):
                return data
            return []
        except Exception as exc:
            self.logger.warning("estimates_fetch_failed", symbol=symbol, error=str(exc))
            return []

    # ------------------------------------------------------------------
    # Metric computation
    # ------------------------------------------------------------------

    def _compute_metrics(
        self,
        surprises: list[dict],
        estimates: list[dict],
        symbol: str,
    ) -> dict:
        """
        Compute metrics 1–5 from FMP earnings surprises data.

        FMP surprise record structure:
            {
                "date": "2024-08-30",
                "symbol": "1155.KL",
                "actualEarningResult": 0.45,      # actual EPS
                "estimatedEarning": 0.42,          # consensus EPS estimate
                "actualRevenue": 12345000000,      # actual revenue (MYR)
                "estimatedRevenue": 11800000000,   # consensus revenue estimate
            }
        """
        # Sort newest → oldest
        surprises_sorted = sorted(
            surprises,
            key=lambda x: x.get("date", ""),
            reverse=True,
        )

        # Use last N quarters (up to 8)
        window = surprises_sorted[:8]
        n = len(window)

        if n == 0:
            return {}

        # Track beats per quarter
        rev_beats = []
        eps_beats = []
        rev_surprise_pcts = []
        eps_surprise_pcts = []

        for q in window:
            actual_eps = q.get("actualEarningResult")
            est_eps = q.get("estimatedEarning")
            actual_rev = q.get("actualRevenue")
            est_rev = q.get("estimatedRevenue")

            # EPS beat
            if actual_eps is not None and est_eps is not None:
                eps_beats.append(1 if actual_eps > est_eps else 0)
                if est_eps != 0:
                    eps_surprise_pcts.append((actual_eps - est_eps) / abs(est_eps) * 100)

            # Revenue beat
            if actual_rev is not None and est_rev is not None:
                rev_beats.append(1 if actual_rev > est_rev else 0)
                if est_rev != 0:
                    rev_surprise_pcts.append((actual_rev - est_rev) / abs(est_rev) * 100)

        # Metric 1: Rev beat rate
        rev_beat_rate = sum(rev_beats) / len(rev_beats) if rev_beats else None
        # Metric 2: EPS beat rate
        eps_beat_rate = sum(eps_beats) / len(eps_beats) if eps_beats else None
        # Metric 3: Avg rev surprise %
        avg_rev_surprise = sum(rev_surprise_pcts) / len(rev_surprise_pcts) if rev_surprise_pcts else None
        # Metric 4: Avg EPS surprise %
        avg_eps_surprise = sum(eps_surprise_pcts) / len(eps_surprise_pcts) if eps_surprise_pcts else None
        # Metric 5: Consecutive beats (both rev AND EPS must beat in same quarter)
        consecutive = self._count_consecutive_beats(surprises_sorted)

        # As-of date = most recent quarter
        as_of_date_str = surprises_sorted[0].get("date", "")
        try:
            as_of_date = date.fromisoformat(as_of_date_str)
        except (ValueError, TypeError):
            as_of_date = date.today()

        # Forward PE from estimates (most recent forward quarter)
        forward_pe_this = self._extract_forward_pe(estimates, symbol)

        return {
            "as_of_date": as_of_date,
            "rev_beat_rate_8q": round(rev_beat_rate, 4) if rev_beat_rate is not None else None,
            "eps_beat_rate_8q": round(eps_beat_rate, 4) if eps_beat_rate is not None else None,
            "avg_rev_surprise_pct": round(avg_rev_surprise, 4) if avg_rev_surprise is not None else None,
            "avg_eps_surprise_pct": round(avg_eps_surprise, 4) if avg_eps_surprise is not None else None,
            "consecutive_beats": consecutive,
            "source": "fmp",
            "quarters_used": n,
            # Passed through to valuation pipeline
            "_forward_pe_this": forward_pe_this,
        }

    @staticmethod
    def _count_consecutive_beats(surprises_sorted: list[dict]) -> int:
        """
        Count the current unbroken streak where BOTH rev AND EPS beat estimates.
        Surprises must be sorted newest-first.
        """
        streak = 0
        for q in surprises_sorted:
            actual_eps = q.get("actualEarningResult")
            est_eps = q.get("estimatedEarning")
            actual_rev = q.get("actualRevenue")
            est_rev = q.get("estimatedRevenue")

            eps_ok = actual_eps is not None and est_eps is not None and actual_eps > est_eps
            rev_ok = actual_rev is not None and est_rev is not None and actual_rev > est_rev

            # If either estimate is missing, we can't confirm a beat — break streak
            if not eps_ok or not rev_ok:
                break
            streak += 1
        return streak

    @staticmethod
    def _extract_forward_pe(estimates: list[dict], symbol: str) -> float | None:
        """
        Extract forward PE from FMP analyst estimates.
        FMP estimates include estimatedEpsAvg and estimatedRevenueLow/Avg/High.
        We compute forward PE as: current price / forward EPS estimate.
        """
        # Note: FMP analyst-estimates doesn't return a direct "forward PE"
        # We return None here; the valuation parser will compute it from
        # yfinance market price + FMP EPS estimate if needed.
        return None
