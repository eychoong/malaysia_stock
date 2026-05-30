"""
Warrant IV Extractor — Metric 9: Options_IV_Rank.

Source: Malaysia Warrants Portal (malaysiawarrants.com.my)
"""
from __future__ import annotations

import json
from datetime import date
from typing import Any
import requests

from malaysia_stock import config
from malaysia_stock.utils.logging import get_logger

logger = get_logger(__name__)

# Active screener JSON API endpoint
_SCREENER_URL = (
    "https://www.malaysiawarrants.com.my/apimqmy/ScreenerJSONServlet"
    "?underlying=mystocks&type=all&issuer=all&maturity=all&moneyness=all"
    "&moneynessPercent=all&effectiveGearing=all&expiry=all&indicator=all"
    "&sortBy=&sortOrder=asc"
)


class WarrantIVExtractor:
    """
    Extracts structured warrant implied volatility to proxy Options IV Rank.
    Fetches the Malaysia Warrants screener JSON endpoint directly.
    """

    def __init__(self) -> None:
        self.logger = get_logger(__name__)

    def fetch(self, symbol: str, bursa_code: str, **kwargs: Any) -> dict:
        """
        Fetch warrant IV rank for the given stock.

        Args:
            symbol:     Full symbol e.g. "1155.KL"
            bursa_code: 4-digit code e.g. "1155"

        Returns:
            dict with options_iv_rank, warrant_ticker, or {} if unavailable.
        """
        self.logger.info("warrant_iv_fetch_start", symbol=symbol, bursa_code=bursa_code)

        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
            "Accept": "application/json",
            "Referer": "https://www.malaysiawarrants.com.my/tools/warrantsearch/",
        }

        try:
            resp = requests.get(_SCREENER_URL, headers=headers, timeout=15)
            resp.raise_for_status()
            raw_data = resp.json()
        except Exception as exc:
            self.logger.error("warrant_screener_fetch_failed", symbol=symbol, error=str(exc))
            return {}

        warrants = raw_data.get("data", [])
        if not warrants:
            self.logger.warning("warrant_screener_empty_data", symbol=symbol)
            return {}

        # Filter warrants belonging to this underlying stock (Bursa warrant codes start with bursa_code)
        matching_warrants = [
            w for w in warrants
            if str(w.get("ticker", "")).startswith(bursa_code)
        ]

        if not matching_warrants:
            self.logger.info("no_matching_warrants_found", symbol=symbol, bursa_code=bursa_code)
            return {}

        # Pick the best/most representative call warrant
        best = self._pick_best_warrant(matching_warrants)
        if not best:
            return {}

        # Note the spelling key in the API JSON: "impliedVolalitiy"
        current_iv_str = best.get("impliedVolalitiy")
        warrant_ticker = best.get("dwSymbol") or best.get("ticker") or ""

        iv_rank = None
        if current_iv_str is not None:
            try:
                # Convert e.g. "25.4" to float -> 0.2540 (which is a valid 0-1 percentile/rate)
                # Since YRHIGH and YRLOW are "-" (empty), we use the absolute IV rate as a proxy.
                current_iv = float(str(current_iv_str).replace("%", "").strip())
                iv_rank = round(current_iv / 100.0, 4)
            except (ValueError, TypeError):
                pass

        return {
            "as_of_date": date.today(),
            "options_iv_rank": iv_rank,
            "warrant_ticker": warrant_ticker,
        }

    @staticmethod
    def _pick_best_warrant(warrants: list[dict]) -> dict | None:
        """
        Select the most representative warrant for IV computation.
        Preference: Call warrants ("C") > highest volume ("tradeVolume") > nearest expiry.
        """
        # Filter call warrants
        calls = [w for w in warrants if str(w.get("type", "")).upper() in ("CALL", "C", "CW")]
        candidates = calls if calls else warrants

        # Sort by trade volume descending
        try:
            candidates.sort(
                key=lambda w: float(str(w.get("tradeVolume", 0)).replace(",", "").strip() or 0),
                reverse=True,
            )
        except (TypeError, ValueError):
            pass

        return candidates[0] if candidates else None
