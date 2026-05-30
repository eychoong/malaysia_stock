"""
Tests for parsers — fundamentals, surprises, valuation.
"""
from __future__ import annotations

from datetime import date

import pytest

from malaysia_stock.parsers.fundamentals_parser import parse_fundamentals
from malaysia_stock.parsers.surprises_parser import parse_surprises
from malaysia_stock.parsers.valuation_parser import parse_valuation, build_peer_pe_map


# ---------------------------------------------------------------------------
# Fundamentals Parser
# ---------------------------------------------------------------------------

class TestFundamentalsParser:

    VALID_RAW = {
        "as_of_date": date(2024, 3, 31),
        "rev_yoy_growth": 0.12,
        "net_income_yoy_growth": 0.08,
        "gross_margin_delta_qoq": 0.005,
        "operating_margin_delta_qoq": -0.002,
        "fcf_yield": 0.035,
        "revenue_current": 12_000_000_000.0,
        "revenue_yoy": 10_714_285_714.0,
        "market_cap": 95_000_000_000.0,
        "data_source": "yfinance",
    }

    def test_valid_raw_returns_row(self):
        row = parse_fundamentals(self.VALID_RAW, ticker_id=1)
        assert row is not None
        assert row["ticker_id"] == 1
        assert row["as_of_date"] == date(2024, 3, 31)
        assert row["rev_yoy_growth"] == pytest.approx(0.12)

    def test_missing_as_of_date_returns_none(self):
        raw = {**self.VALID_RAW, "as_of_date": None}
        assert parse_fundamentals(raw, ticker_id=1) is None

    def test_all_metrics_null_returns_none(self):
        raw = {
            "as_of_date": date(2024, 3, 31),
            "rev_yoy_growth": None,
            "net_income_yoy_growth": None,
            "gross_margin_delta_qoq": None,
            "operating_margin_delta_qoq": None,
            "fcf_yield": None,
        }
        assert parse_fundamentals(raw, ticker_id=1) is None

    def test_partial_metrics_allowed(self):
        """Only FCF yield available → still valid"""
        raw = {
            "as_of_date": date(2024, 3, 31),
            "rev_yoy_growth": None,
            "net_income_yoy_growth": None,
            "gross_margin_delta_qoq": None,
            "operating_margin_delta_qoq": None,
            "fcf_yield": 0.035,
        }
        row = parse_fundamentals(raw, ticker_id=1)
        assert row is not None
        assert row["fcf_yield"] == pytest.approx(0.035)

    def test_empty_raw_returns_none(self):
        assert parse_fundamentals({}, ticker_id=1) is None


# ---------------------------------------------------------------------------
# Surprises Parser
# ---------------------------------------------------------------------------

class TestSurprisesParser:

    VALID_RAW = {
        "as_of_date": date(2024, 3, 31),
        "rev_beat_rate_8q": 0.875,
        "eps_beat_rate_8q": 0.75,
        "avg_rev_surprise_pct": 3.5,
        "avg_eps_surprise_pct": 5.2,
        "consecutive_beats": 2,
        "source": "fmp",
        "quarters_used": 8,
    }

    def test_valid_raw_returns_row(self):
        row = parse_surprises(self.VALID_RAW, ticker_id=2)
        assert row is not None
        assert row["rev_beat_rate_8q"] == pytest.approx(0.875)
        assert row["source"] == "fmp"

    def test_no_beat_rates_returns_none(self):
        raw = {
            "as_of_date": date(2024, 3, 31),
            "rev_beat_rate_8q": None,
            "eps_beat_rate_8q": None,
        }
        assert parse_surprises(raw, ticker_id=2) is None

    def test_klse_source_accepted(self):
        raw = {**self.VALID_RAW, "source": "klse_i3investor"}
        row = parse_surprises(raw, ticker_id=2)
        assert row["source"] == "klse_i3investor"


# ---------------------------------------------------------------------------
# Valuation Parser
# ---------------------------------------------------------------------------

class TestValuationParser:

    YFINANCE_RAW = {
        "as_of_date": date(2024, 3, 31),
        "trailing_pe": 12.5,
        "eps_growth_5yr": 0.08,
        "forward_ps": 2.1,
        "peg_ratio": 1.5,
        "price_to_sales": 2.0,
        "market_cap": 95_000_000_000.0,
        "data_source": "yfinance",
    }

    def test_peer_pe_z_score_cheaper_than_peers(self):
        """Stock PE=12.5, peer median=15, stddev=2 → z-score = (12.5-15)/2 = -1.25"""
        row = parse_valuation(
            yfinance_raw=self.YFINANCE_RAW,
            fmp_raw={},
            ticker_id=3,
            symbol="1155.KL",
            sector="Finance",
            peer_pe_values=[14.0, 15.0, 16.0, 17.0, 13.0],
            peer_symbols=["1295.KL", "1023.KL", "5819.KL", "1082.KL", "1066.KL"],
        )
        assert row is not None
        # Stock is cheaper than sector median → negative z-score
        assert row["forward_pe_vs_peers"] < 0
        # Discount is positive (stock is discounted vs peers)
        assert row["forward_pe_discount"] > 0

    def test_build_peer_pe_map(self):
        """Verify sector grouping from yfinance cache."""
        cache = {
            "1155.KL": {"trailing_pe": 12.5, "eps_growth_5yr": 0.08, "as_of_date": date.today()},
            "1295.KL": {"trailing_pe": 15.0, "eps_growth_5yr": 0.10, "as_of_date": date.today()},
            "5347.KL": {"trailing_pe": 18.0, "eps_growth_5yr": 0.05, "as_of_date": date.today()},
        }
        sector_map = {
            "1155.KL": "Finance",
            "1295.KL": "Finance",
            "5347.KL": "Utilities",
        }
        peer_map = build_peer_pe_map(cache, sector_map)
        assert "Finance" in peer_map
        assert "Utilities" in peer_map
        assert len(peer_map["Finance"][0]) == 2  # 2 Finance PEs
        assert len(peer_map["Utilities"][0]) == 1  # 1 Utility PE

    def test_empty_peers_produces_null_peer_metrics(self):
        """No peers → forward_pe_vs_peers and discount should be None"""
        row = parse_valuation(
            yfinance_raw=self.YFINANCE_RAW,
            fmp_raw={},
            ticker_id=3,
            symbol="1155.KL",
            sector="Finance",
            peer_pe_values=[],
            peer_symbols=[],
        )
        assert row is not None
        assert row["forward_pe_vs_peers"] is None
        assert row["forward_pe_discount"] is None
