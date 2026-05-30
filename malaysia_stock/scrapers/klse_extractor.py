"""
KLSE i3investor Extractor — Fallback for Earning Surprises (Metrics 1–5).

Used when FMP has insufficient coverage for a ticker.

Source: klse.i3investor.com
    - /web/stock/quarterly/{code}  → Quarterly results table (revenue, profit, EPS)

IMPORTANT: i3investor provides actual reported values only — NOT analyst estimates.
Because no free source provides consensus revenue estimates for Bursa stocks,
this extractor computes "surprise" as actual vs. prior-year-quarter comparison
(a directional proxy, not a true beat-vs-estimate metric).

When FMP has estimate data → use FMPExtractor (true surprise).
When FMP has no data → use this extractor (directional proxy).

Strategy:
    - Beat = quarter where YoY growth improved AND was positive
    - Rev_Beat_Rate_8Q = fraction of quarters where revenue exceeded prior year Q
    - EPS_Beat_Rate_8Q = fraction of quarters where EPS exceeded prior year Q
    - avg_rev_surprise_pct = avg YoY revenue growth % over last 8 quarters
    - avg_eps_surprise_pct = avg YoY EPS growth % over last 8 quarters
    - consecutive_beats = current unbroken streak of YoY improvements
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any

import pandas as pd
from bs4 import BeautifulSoup

from malaysia_stock.scrapers.base import BaseExtractor
from malaysia_stock.utils.logging import get_logger

logger = get_logger(__name__)

# i3investor quarterly URL pattern (stock code = 4-digit Bursa code, no .KL)
_QUARTERLY_URL = "https://klse.i3investor.com/web/stock/financial-quarter/{code}"
_FINANCIALS_URL = "https://klse.i3investor.com/web/stock/financial-summary/{code}"

# Minimal realistic browser headers for i3investor
_I3_HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://klse.i3investor.com/",
    "DNT": "1",
    "Upgrade-Insecure-Requests": "1",
}


class KLSEExtractor(BaseExtractor):
    """
    Fallback extractor for earning surprise proxies from klse.i3investor.com.
    Uses pandas.read_html() first; falls back to BeautifulSoup table parsing.
    """

    SOURCE_NAME = "klse_i3investor"

    def fetch(self, symbol: str, bursa_code: str | None = None, **kwargs: Any) -> dict:
        """
        Args:
            symbol:     Full symbol e.g. "1155.KL"
            bursa_code: 4-digit Bursa code e.g. "1155" (derived from symbol if not provided)

        Returns:
            dict with earning_surprises model fields (proxy values, source='klse_i3investor')
        """
        code = bursa_code or symbol.replace(".KL", "").replace(".KL", "").strip()
        self.logger.info("fetch_start", symbol=symbol, code=code)

        df = self._fetch_quarterly_table(code)
        if df is None or df.empty:
            self.logger.warning("no_quarterly_data", symbol=symbol, code=code)
            return {}

        return self._compute_metrics(df, symbol)

    # ------------------------------------------------------------------
    # Fetch
    # ------------------------------------------------------------------

    def _fetch_quarterly_table(self, code: str) -> pd.DataFrame | None:
        """Attempt to scrape the quarterly results table."""
        url = _QUARTERLY_URL.format(code=code)
        try:
            resp = self.get(url, headers=_I3_HEADERS)
            html = resp.text

            # Try fast path: pandas.read_html
            from io import StringIO
            tables = pd.read_html(StringIO(html), flavor="lxml")
            for tbl in tables:
                df = self._identify_quarterly_table(tbl)
                if df is not None:
                    if df.empty:
                        import re
                        import json
                        match = re.search(r"var\s+dtdata\s*=\s*(\[.*?\]);", html, re.DOTALL)
                        if match:
                            try:
                                data_list = json.loads(match.group(1))
                                n_cols = len(tbl.columns)
                                data_list = [row[:n_cols] for row in data_list]
                                df = pd.DataFrame(data_list, columns=tbl.columns)
                                self.logger.info("table_loaded_via_dtdata_js", code=code, rows=len(df))
                            except Exception as json_err:
                                self.logger.error("dtdata_json_parse_failed", code=code, error=str(json_err))
                    
                    if not df.empty:
                        self.logger.info("table_found_via_pandas", code=code, rows=len(df))
                        return df

            # Fallback: BeautifulSoup
            return self._parse_bs4(html, code)

        except Exception as exc:
            self.logger.error("fetch_failed", code=code, error=str(exc))
            return None

    @staticmethod
    def _identify_quarterly_table(df: pd.DataFrame) -> pd.DataFrame | None:
        """
        Identify if a DataFrame looks like the quarterly results table.
        Heuristic: must have columns mentioning revenue/profit/EPS.
        """
        cols_lower = [str(c).lower() for c in df.columns]
        revenue_signals = {"revenue", "turnover", "sales"}
        profit_signals = {"profit", "net income", "pat", "net profit", "np", "pbt"}
        if any(any(s in c for s in revenue_signals) for c in cols_lower) and \
           any(any(s in c for s in profit_signals) for c in cols_lower):
            return df
        return None

    def _parse_bs4(self, html: str, code: str) -> pd.DataFrame | None:
        """BeautifulSoup fallback for table extraction."""
        soup = BeautifulSoup(html, "lxml")

        # Look for tables with financial data
        for table in soup.find_all("table"):
            headers = [th.get_text(strip=True) for th in table.find_all("th")]
            headers_lower = [h.lower() for h in headers]

            has_revenue = any("revenue" in h or "turnover" in h for h in headers_lower)
            has_profit = any("profit" in h or "income" in h or "pat" in h or "np" in h or "pbt" in h for h in headers_lower)

            if has_revenue and has_profit:
                rows = []
                for tr in table.find_all("tr"):
                    cells = [td.get_text(strip=True) for td in tr.find_all(["td", "th"])]
                    if cells:
                        rows.append(cells)
                if len(rows) > 2:
                    df = pd.DataFrame(rows[1:], columns=rows[0])
                    self.logger.info("table_found_via_bs4", code=code, rows=len(df))
                    return df
        return None

    # ------------------------------------------------------------------
    # Metric computation (proxy beat rates from YoY comparison)
    # ------------------------------------------------------------------

    def _compute_metrics(self, df: pd.DataFrame, symbol: str) -> dict:
        """
        Compute proxy beat rate metrics from quarterly actuals.
        """
        # Normalise column names
        df.columns = [str(c).strip().lower() for c in df.columns]

        revenue = self._extract_numeric_series(df, ["revenue", "turnover", "sales"])
        net_income = self._extract_numeric_series(df, ["net profit", "profit", "pat", "net income", "np", "pbt"])
        eps = self._extract_numeric_series(df, ["eps", "earning per share"])

        if revenue.empty and net_income.empty:
            return {}

        # Use last 8 quarters
        window = 8
        rev_yoy_growths = self._yoy_growth_series(revenue, window)
        eps_yoy_growths = self._yoy_growth_series(eps if not eps.empty else net_income, window)

        rev_beats = [1 if g > 0 else 0 for g in rev_yoy_growths if g is not None]
        eps_beats = [1 if g > 0 else 0 for g in eps_yoy_growths if g is not None]

        rev_beat_rate = sum(rev_beats) / len(rev_beats) if rev_beats else None
        eps_beat_rate = sum(eps_beats) / len(eps_beats) if eps_beats else None
        avg_rev_surprise = sum(r for r in rev_yoy_growths if r is not None) / len(rev_yoy_growths) * 100 if rev_yoy_growths else None
        avg_eps_surprise = sum(r for r in eps_yoy_growths if r is not None) / len(eps_yoy_growths) * 100 if eps_yoy_growths else None
        consecutive = self._count_consecutive_yoy_beats(rev_yoy_growths, eps_yoy_growths)

        return {
            "as_of_date": date.today(),  # Best available; i3investor shows latest filing date
            "rev_beat_rate_8q": round(rev_beat_rate, 4) if rev_beat_rate is not None else None,
            "eps_beat_rate_8q": round(eps_beat_rate, 4) if eps_beat_rate is not None else None,
            "avg_rev_surprise_pct": round(avg_rev_surprise, 4) if avg_rev_surprise is not None else None,
            "avg_eps_surprise_pct": round(avg_eps_surprise, 4) if avg_eps_surprise is not None else None,
            "consecutive_beats": consecutive,
            "source": "klse_i3investor",
            "quarters_used": max(len(rev_beats), len(eps_beats)),
        }

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _extract_numeric_series(df: pd.DataFrame, col_hints: list[str]) -> pd.Series:
        """Find a column matching any hint and return as cleaned numeric series."""
        for hint in col_hints:
            matches = [c for c in df.columns if hint in c]
            if matches:
                raw = df[matches[0]]
                # Strip commas, parentheses (negatives), MYR symbols
                cleaned = raw.astype(str).str.replace(r"[,\sMYR]", "", regex=True)
                cleaned = cleaned.str.replace(r"\(([0-9.]+)\)", r"-\1", regex=True)
                cleaned = cleaned.str.replace(r"[^0-9.\-]", "", regex=True)
                series = pd.to_numeric(cleaned, errors="coerce")
                if series.notna().sum() > 0:
                    return series.reset_index(drop=True)
        return pd.Series(dtype=float)

    @staticmethod
    def _yoy_growth_series(series: pd.Series, window: int) -> list[float | None]:
        """Compute YoY growth for last N quarters where Q_n / Q_{n-4} - 1."""
        if series.empty or len(series) < 5:
            return []
        results = []
        # i3investor returns newest-first; reverse to oldest-first for indexing
        arr = list(series)[::-1]
        n_usable = min(window, len(arr) - 4)
        for i in range(4, 4 + n_usable):
            current = arr[i]
            prior = arr[i - 4]
            if pd.isna(current) or pd.isna(prior) or prior == 0:
                results.append(None)
            else:
                results.append(float((current - prior) / abs(prior)))
        return results[-window:]  # return most recent window

    @staticmethod
    def _count_consecutive_yoy_beats(
        rev_growths: list[float | None],
        eps_growths: list[float | None],
    ) -> int:
        """Count unbroken streak of quarters where BOTH rev AND EPS YoY were positive."""
        streak = 0
        for rev, eps in zip(rev_growths, eps_growths):
            if rev is not None and eps is not None and rev > 0 and eps > 0:
                streak += 1
            else:
                break
        return streak
