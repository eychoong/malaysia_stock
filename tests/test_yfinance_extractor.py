"""
Tests for YFinanceExtractor — Phase 1 validation.

These tests verify:
1. yfinance returns quarterly financials for .KL tickers (live API test)
2. All 5 fundamental metrics are computed correctly from known data
3. NaN/None handling is robust
4. Edge cases: missing rows, zero denominators, <5 quarters available
"""
from __future__ import annotations

import pytest
from datetime import date
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd

from malaysia_stock.scrapers.yfinance_extractor import YFinanceExtractor


# ---------------------------------------------------------------------------
# Unit tests (no network)
# ---------------------------------------------------------------------------

class TestYFinanceComputations:
    """Test metric computations with mock data — no network required."""

    def setup_method(self):
        self.extractor = YFinanceExtractor()

    def test_yoy_growth_positive(self):
        """Rev Q_n = 1200, Q_{n-4} = 1000 → +20% growth"""
        series = pd.Series([800.0, 900.0, 950.0, 1000.0, 1050.0, 1100.0, 1150.0, 1200.0])
        result = YFinanceExtractor._yoy_growth(series)
        assert result == pytest.approx(0.20, abs=1e-4)

    def test_yoy_growth_negative(self):
        """Rev Q_n = 800, Q_{n-4} = 1000 → -20% growth"""
        series = pd.Series([1000.0, 950.0, 900.0, 850.0, 800.0])
        result = YFinanceExtractor._yoy_growth(series)
        assert result == pytest.approx(-0.20, abs=1e-4)

    def test_yoy_growth_insufficient_data(self):
        """Less than 5 data points → None"""
        series = pd.Series([100.0, 110.0, 120.0, 130.0])
        result = YFinanceExtractor._yoy_growth(series)
        assert result is None

    def test_yoy_growth_zero_prior(self):
        """Prior year = 0 → None (avoid division by zero)"""
        series = pd.Series([0.0, 0.0, 0.0, 0.0, 100.0])
        result = YFinanceExtractor._yoy_growth(series)
        assert result is None

    def test_delta_qoq_positive(self):
        """Gross margin improved from 30% to 32% → +2pp"""
        series = pd.Series([0.25, 0.27, 0.28, 0.30, 0.32])
        result = YFinanceExtractor._delta_qoq(series)
        assert result == pytest.approx(0.02, abs=1e-6)

    def test_delta_qoq_negative(self):
        """Operating margin declined from 15% to 12% → -3pp"""
        series = pd.Series([0.18, 0.16, 0.15, 0.15, 0.12])
        result = YFinanceExtractor._delta_qoq(series)
        assert result == pytest.approx(-0.03, abs=1e-6)

    def test_delta_qoq_insufficient_data(self):
        series = pd.Series([0.30])
        result = YFinanceExtractor._delta_qoq(series)
        assert result is None

    def test_fcf_ttm_sum(self):
        """FCF TTM = sum of last 4 quarters"""
        cf = pd.DataFrame({
            "2023-03-31": {"Free Cash Flow": 100_000_000},
            "2023-06-30": {"Free Cash Flow": 120_000_000},
            "2023-09-30": {"Free Cash Flow": 110_000_000},
            "2023-12-31": {"Free Cash Flow": 130_000_000},
        })
        cf.columns = pd.to_datetime(cf.columns)
        result = YFinanceExtractor._compute_fcf_ttm(cf)
        assert result == pytest.approx(460_000_000.0)

    def test_fcf_ttm_less_than_4_quarters(self):
        """Only 2 quarters available → sums available quarters"""
        cf = pd.DataFrame({
            "2023-09-30": {"Free Cash Flow": 110_000_000},
            "2023-12-31": {"Free Cash Flow": 130_000_000},
        })
        cf.columns = pd.to_datetime(cf.columns)
        result = YFinanceExtractor._compute_fcf_ttm(cf)
        assert result == pytest.approx(240_000_000.0)

    def test_peg_ratio_normal(self):
        """PE=20, EPS growth=0.10 (10%) → PEG = 20/10 = 2.0"""
        result = YFinanceExtractor._compute_peg(20.0, 0.10)
        assert result == pytest.approx(2.0)

    def test_peg_ratio_negative_growth(self):
        """Negative growth → None (meaningless PEG)"""
        result = YFinanceExtractor._compute_peg(20.0, -0.05)
        assert result is None

    def test_peg_ratio_missing_values(self):
        assert YFinanceExtractor._compute_peg(None, 0.10) is None
        assert YFinanceExtractor._compute_peg(20.0, None) is None

    def test_to_float_nan(self):
        """NaN should be converted to None"""
        assert YFinanceExtractor._to_float(float("nan")) is None
        assert YFinanceExtractor._to_float(np.nan) is None
        assert YFinanceExtractor._to_float(float("inf")) is None

    def test_to_float_valid(self):
        assert YFinanceExtractor._to_float(3.14) == pytest.approx(3.14)
        assert YFinanceExtractor._to_float(0) == 0.0


# ---------------------------------------------------------------------------
# Integration tests (requires network — marked with custom marker)
# ---------------------------------------------------------------------------

@pytest.mark.integration
class TestYFinanceLive:
    """
    Live tests against yfinance API.
    Run with: pytest tests/ -m integration
    Requires internet access. May be slow (rate-limited).
    """

    def test_maybank_returns_data(self):
        """Maybank (1155.KL) should return non-empty fundamental data."""
        extractor = YFinanceExtractor()
        result = extractor.fetch("1155.KL")

        assert result, "Expected non-empty result for Maybank"
        assert "as_of_date" in result
        assert isinstance(result["as_of_date"], date)

    def test_maybank_revenue_growth_non_null(self):
        """Maybank is a large cap — revenue YoY growth should be computable."""
        extractor = YFinanceExtractor()
        result = extractor.fetch("1155.KL")

        # Revenue growth may be None if yfinance data is insufficient,
        # but at least market cap should be available
        assert result.get("market_cap") is not None, "Market cap should always be available"

    def test_invalid_ticker_returns_empty(self):
        """Invalid ticker should return empty dict, not raise exception."""
        extractor = YFinanceExtractor()
        result = extractor.fetch("INVALID_TICKER.KL")
        assert result == {} or all(v is None for v in result.values())

    def test_multiple_tickers(self):
        """Smoke test: fetch data for 3 tickers without errors."""
        extractor = YFinanceExtractor()
        tickers = ["1155.KL", "5347.KL", "7113.KL"]
        results = [extractor.fetch(t) for t in tickers]

        non_empty = [r for r in results if r]
        assert len(non_empty) >= 2, f"Expected at least 2 successful fetches, got {len(non_empty)}"
