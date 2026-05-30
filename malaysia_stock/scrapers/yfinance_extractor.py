"""
YFinance Extractor — Metrics 10–14 (Fundamentals) + 17, 18 (Valuation inputs).

Extracts from yfinance:
    - Quarterly financials: Revenue, Gross Profit, Operating Income, Net Income
    - Quarterly cash flow: Free Cash Flow
    - Info: Market Cap, Trailing PE, Price-to-Sales, 5yr EPS growth

Computed metrics returned:
    10. rev_yoy_growth              (Revenue Q_n vs Q_{n-4})
    11. net_income_yoy_growth       (Net Income Q_n vs Q_{n-4})
    12. gross_margin_delta_qoq      (Gross Margin Q_n - Q_{n-1}, in pp)
    13. operating_margin_delta_qoq  (Operating Margin Q_n - Q_{n-1}, in pp)
    14. fcf_yield                   (FCF TTM / Market Cap)
    17. forward_ps                  (Market Cap / Revenue TTM)
    18. peg_ratio                   (Trailing PE / 5yr EPS growth rate)
"""
from __future__ import annotations

from datetime import date
from typing import Any

import numpy as np
import pandas as pd
import yfinance as yf

from malaysia_stock.scrapers.base import BaseExtractor
from malaysia_stock.utils.logging import get_logger

logger = get_logger(__name__)


class YFinanceExtractor(BaseExtractor):
    """Extracts fundamental and partial valuation data via yfinance."""

    SOURCE_NAME = "yfinance"

    def fetch(self, symbol: str, **kwargs: Any) -> dict:
        """
        Fetch and compute metrics 10–14, 17, 18 for the given Bursa symbol.

        Args:
            symbol: Bursa ticker with .KL suffix (e.g. "1155.KL")

        Returns:
            dict with keys matching model column names, or empty dict on failure.
        """
        self.logger.info("fetch_start", symbol=symbol)
        try:
            ticker = yf.Ticker(symbol)
            return self._extract(ticker, symbol)
        except Exception as exc:
            self.logger.error("fetch_failed", symbol=symbol, error=str(exc))
            return {}

    # ------------------------------------------------------------------
    # Private extraction logic
    # ------------------------------------------------------------------

    def _extract(self, ticker: yf.Ticker, symbol: str) -> dict:
        info = self._safe_info(ticker)
        quarterly_fin = self._safe_quarterly_financials(ticker)
        quarterly_cf = self._safe_quarterly_cashflow(ticker)

        if quarterly_fin.empty:
            self.logger.warning("no_quarterly_financials", symbol=symbol)
            return {}

        # Sort columns by date ascending (yfinance returns newest first)
        quarterly_fin = quarterly_fin.sort_index(axis=1)
        quarterly_cf = quarterly_cf.sort_index(axis=1) if not quarterly_cf.empty else pd.DataFrame()

        # Most recent quarter end date
        as_of_date: date = quarterly_fin.columns[-1].date()

        # ── Revenue ───────────────────────────────────────────────────
        revenue = self._get_row(quarterly_fin, [
            "Total Revenue", "Revenue", "TotalRevenue"
        ])

        # ── Gross Profit & Gross Margin ───────────────────────────────
        gross_profit = self._get_row(quarterly_fin, [
            "Gross Profit", "GrossProfit"
        ])
        gross_margin = (gross_profit / revenue).replace([np.inf, -np.inf], np.nan)

        # ── Operating Income & Operating Margin ───────────────────────
        op_income = self._get_row(quarterly_fin, [
            "Operating Income", "EBIT", "OperatingIncome"
        ])
        op_margin = (op_income / revenue).replace([np.inf, -np.inf], np.nan)

        # ── Net Income ────────────────────────────────────────────────
        net_income = self._get_row(quarterly_fin, [
            "Net Income", "NetIncome", "Net Income Common Stockholders"
        ])

        # ── Free Cash Flow (TTM) ──────────────────────────────────────
        fcf_ttm = self._compute_fcf_ttm(quarterly_cf)

        # ── Market Cap ────────────────────────────────────────────────
        market_cap = info.get("marketCap") or info.get("market_cap")

        # ── Compute metrics ───────────────────────────────────────────
        rev_yoy_growth = self._yoy_growth(revenue)
        net_income_yoy_growth = self._yoy_growth(net_income)
        gross_margin_delta_qoq = self._delta_qoq(gross_margin)
        op_margin_delta_qoq = self._delta_qoq(op_margin)
        fcf_yield = self._safe_divide(fcf_ttm, market_cap)

        # ── Valuation inputs (metrics 17, 18) ─────────────────────────
        revenue_ttm = revenue.iloc[-4:].sum() if len(revenue) >= 4 else None
        forward_ps = self._safe_divide(market_cap, revenue_ttm)

        trailing_pe = info.get("trailingPE")
        eps_growth_5yr = info.get("earningsGrowth") or info.get("earningsQuarterlyGrowth")
        peg_ratio = self._compute_peg(trailing_pe, eps_growth_5yr)

        result = {
            "as_of_date": as_of_date,
            # Metrics
            "rev_yoy_growth": self._to_float(rev_yoy_growth),
            "net_income_yoy_growth": self._to_float(net_income_yoy_growth),
            "gross_margin_delta_qoq": self._to_float(gross_margin_delta_qoq),
            "operating_margin_delta_qoq": self._to_float(op_margin_delta_qoq),
            "fcf_yield": self._to_float(fcf_yield),
            # Valuation inputs
            "forward_ps": self._to_float(forward_ps),
            "peg_ratio": self._to_float(peg_ratio),
            # Raw values for audit
            "revenue_current": self._to_float(revenue.iloc[-1] if len(revenue) >= 1 else None),
            "revenue_yoy": self._to_float(revenue.iloc[-5] if len(revenue) >= 5 else None),
            "net_income_current": self._to_float(net_income.iloc[-1] if len(net_income) >= 1 else None),
            "net_income_yoy": self._to_float(net_income.iloc[-5] if len(net_income) >= 5 else None),
            "gross_margin_current": self._to_float(gross_margin.iloc[-1] if len(gross_margin) >= 1 else None),
            "gross_margin_prior": self._to_float(gross_margin.iloc[-2] if len(gross_margin) >= 2 else None),
            "op_margin_current": self._to_float(op_margin.iloc[-1] if len(op_margin) >= 1 else None),
            "op_margin_prior": self._to_float(op_margin.iloc[-2] if len(op_margin) >= 2 else None),
            "free_cash_flow_ttm": self._to_float(fcf_ttm),
            "market_cap": self._to_float(market_cap),
            "trailing_pe": self._to_float(trailing_pe),
            "eps_growth_5yr": self._to_float(eps_growth_5yr),
            "price_to_sales": self._to_float(info.get("priceToSalesTrailingTwelveMonths")),
            "data_source": "yfinance",
        }

        self.logger.info(
            "fetch_complete",
            symbol=symbol,
            as_of_date=str(as_of_date),
            rev_yoy=result["rev_yoy_growth"],
        )
        return result

    # ------------------------------------------------------------------
    # Data accessors
    # ------------------------------------------------------------------

    @staticmethod
    def _safe_info(ticker: yf.Ticker) -> dict:
        try:
            return ticker.info or {}
        except Exception:
            return {}

    @staticmethod
    def _safe_quarterly_financials(ticker: yf.Ticker) -> pd.DataFrame:
        try:
            df = ticker.quarterly_financials
            return df if df is not None else pd.DataFrame()
        except Exception:
            return pd.DataFrame()

    @staticmethod
    def _safe_quarterly_cashflow(ticker: yf.Ticker) -> pd.DataFrame:
        try:
            df = ticker.quarterly_cashflow
            return df if df is not None else pd.DataFrame()
        except Exception:
            return pd.DataFrame()

    @staticmethod
    def _get_row(df: pd.DataFrame, possible_names: list[str]) -> pd.Series:
        """Return the first matching row from df, or a Series of NaN if not found."""
        for name in possible_names:
            if name in df.index:
                return df.loc[name].astype(float)
        return pd.Series(dtype=float)

    # ------------------------------------------------------------------
    # Computation helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _yoy_growth(series: pd.Series) -> float | None:
        """Compute YoY growth: (Q_n - Q_{n-4}) / |Q_{n-4}|"""
        if series.empty or len(series) < 5:
            return None
        current = series.iloc[-1]
        prior_year = series.iloc[-5]
        if pd.isna(current) or pd.isna(prior_year) or prior_year == 0:
            return None
        return float((current - prior_year) / abs(prior_year))

    @staticmethod
    def _delta_qoq(series: pd.Series) -> float | None:
        """Compute Q_n - Q_{n-1} change."""
        if series.empty or len(series) < 2:
            return None
        current = series.iloc[-1]
        prior = series.iloc[-2]
        if pd.isna(current) or pd.isna(prior):
            return None
        return float(current - prior)

    @staticmethod
    def _compute_fcf_ttm(cf: pd.DataFrame) -> float | None:
        """Sum the last 4 quarters of Free Cash Flow."""
        if cf.empty:
            return None
        for name in ["Free Cash Flow", "FreeCashFlow", "Operating Cash Flow"]:
            if name in cf.index:
                series = cf.loc[name].astype(float).sort_index()
                last4 = series.iloc[-4:]
                if last4.notna().any():
                    return float(last4.sum())
        return None

    @staticmethod
    def _safe_divide(numerator, denominator) -> float | None:
        try:
            if numerator is None or denominator is None:
                return None
            if denominator == 0:
                return None
            return float(numerator) / float(denominator)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _compute_peg(trailing_pe, eps_growth) -> float | None:
        """PEG = Trailing PE / EPS growth rate (as decimal, e.g. 0.12 for 12%)."""
        try:
            if trailing_pe is None or eps_growth is None:
                return None
            growth_pct = float(eps_growth) * 100  # convert to percentage
            if growth_pct <= 0:
                return None
            return float(trailing_pe) / growth_pct
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _to_float(value) -> float | None:
        if value is None:
            return None
        try:
            f = float(value)
            return None if (np.isnan(f) or np.isinf(f)) else f
        except (TypeError, ValueError):
            return None
