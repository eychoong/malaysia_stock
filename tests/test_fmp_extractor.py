"""
Tests for FMPExtractor — Metrics 1–5 validation.
"""
from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock, patch

import pytest

from malaysia_stock.scrapers.fmp_extractor import FMPExtractor


# Sample FMP earnings surprises response
SAMPLE_FMP_SURPRISES = [
    # Q1 2024: Beat both
    {
        "date": "2024-03-31", "symbol": "1155.KL",
        "actualEarningResult": 0.50, "estimatedEarning": 0.45,
        "actualRevenue": 12_000_000_000, "estimatedRevenue": 11_500_000_000,
    },
    # Q4 2023: Beat both
    {
        "date": "2023-12-31", "symbol": "1155.KL",
        "actualEarningResult": 0.48, "estimatedEarning": 0.44,
        "actualRevenue": 11_800_000_000, "estimatedRevenue": 11_200_000_000,
    },
    # Q3 2023: Missed EPS, beat Rev
    {
        "date": "2023-09-30", "symbol": "1155.KL",
        "actualEarningResult": 0.40, "estimatedEarning": 0.43,
        "actualRevenue": 11_500_000_000, "estimatedRevenue": 11_000_000_000,
    },
    # Q2 2023: Missed both
    {
        "date": "2023-06-30", "symbol": "1155.KL",
        "actualEarningResult": 0.38, "estimatedEarning": 0.42,
        "actualRevenue": 10_800_000_000, "estimatedRevenue": 11_100_000_000,
    },
    # Q1 2023: Beat both
    {
        "date": "2023-03-31", "symbol": "1155.KL",
        "actualEarningResult": 0.46, "estimatedEarning": 0.41,
        "actualRevenue": 11_200_000_000, "estimatedRevenue": 10_900_000_000,
    },
    # Q4 2022: Beat both
    {
        "date": "2022-12-31", "symbol": "1155.KL",
        "actualEarningResult": 0.44, "estimatedEarning": 0.40,
        "actualRevenue": 10_500_000_000, "estimatedRevenue": 10_200_000_000,
    },
    # Q3 2022: Missed EPS, beat Rev
    {
        "date": "2022-09-30", "symbol": "1155.KL",
        "actualEarningResult": 0.38, "estimatedEarning": 0.40,
        "actualRevenue": 10_200_000_000, "estimatedRevenue": 9_900_000_000,
    },
    # Q2 2022: Beat both
    {
        "date": "2022-06-30", "symbol": "1155.KL",
        "actualEarningResult": 0.42, "estimatedEarning": 0.39,
        "actualRevenue": 9_800_000_000, "estimatedRevenue": 9_500_000_000,
    },
]


class TestFMPExtractorMetrics:
    """Test beat rate computations with known data."""

    def setup_method(self):
        with patch.dict("os.environ", {"FMP_API_KEY": "test_key"}):
            self.extractor = FMPExtractor()

    def _compute(self, surprises):
        return self.extractor._compute_metrics(surprises, [], "1155.KL")

    def test_rev_beat_rate_8q(self):
        """7 out of 8 quarters had revenue beats → 0.875"""
        result = self._compute(SAMPLE_FMP_SURPRISES)
        assert result["rev_beat_rate_8q"] == pytest.approx(7/8, abs=1e-4)

    def test_eps_beat_rate_8q(self):
        """
        EPS beats: Q1-24✓, Q4-23✓, Q3-23✗ (0.40<0.43), Q2-23✗ (0.38<0.42),
        Q1-23✓, Q4-22✓, Q3-22✗ (0.38<0.40), Q2-22✓ → 5 of 8 = 0.625
        """
        result = self._compute(SAMPLE_FMP_SURPRISES)
        assert result["eps_beat_rate_8q"] == pytest.approx(5/8, abs=1e-4)

    def test_consecutive_beats(self):
        """Q1 2024 and Q4 2023 both beat; Q3 2023 missed EPS → streak = 2"""
        result = self._compute(SAMPLE_FMP_SURPRISES)
        assert result["consecutive_beats"] == 2

    def test_avg_rev_surprise_pct_positive(self):
        """Average revenue surprise should be positive (mostly beat)"""
        result = self._compute(SAMPLE_FMP_SURPRISES)
        assert result["avg_rev_surprise_pct"] is not None
        assert result["avg_rev_surprise_pct"] > 0

    def test_as_of_date_is_most_recent(self):
        """as_of_date should be the most recent quarter"""
        result = self._compute(SAMPLE_FMP_SURPRISES)
        assert result["as_of_date"] == date(2024, 3, 31)

    def test_quarters_used(self):
        """Should use all 8 quarters"""
        result = self._compute(SAMPLE_FMP_SURPRISES)
        assert result["quarters_used"] == 8

    def test_source_is_fmp(self):
        result = self._compute(SAMPLE_FMP_SURPRISES)
        assert result["source"] == "fmp"

    def test_empty_surprises(self):
        """Empty surprises list → empty dict"""
        result = self._compute([])
        assert result == {}

    def test_fewer_than_8_quarters(self):
        """Only 4 quarters available → still works, quarters_used=4"""
        result = self._compute(SAMPLE_FMP_SURPRISES[:4])
        assert result["quarters_used"] == 4
        assert result["rev_beat_rate_8q"] is not None

    def test_consecutive_streak_all_beats(self):
        """If all 8 beat → streak = 8"""
        all_beats = [
            {
                "date": f"2024-0{i}-30", "symbol": "X.KL",
                "actualEarningResult": 0.5, "estimatedEarning": 0.4,
                "actualRevenue": 1000, "estimatedRevenue": 900,
            }
            for i in range(1, 9)
        ]
        result = self._compute(all_beats)
        assert result["consecutive_beats"] == 8

    def test_missing_revenue_estimate(self):
        """Record with no revenue estimate → skip rev beat for that quarter"""
        partial = [
            {
                "date": "2024-03-31", "symbol": "X.KL",
                "actualEarningResult": 0.5, "estimatedEarning": 0.4,
                "actualRevenue": None, "estimatedRevenue": None,  # missing
            },
            {
                "date": "2023-12-31", "symbol": "X.KL",
                "actualEarningResult": 0.48, "estimatedEarning": 0.44,
                "actualRevenue": 1000, "estimatedRevenue": 900,
            },
        ]
        result = self._compute(partial)
        # EPS beat rate = 2/2 = 1.0
        assert result["eps_beat_rate_8q"] == pytest.approx(1.0)
        # Rev beat rate = 1/1 = 1.0 (only 1 quarter has rev data)
        assert result["rev_beat_rate_8q"] == pytest.approx(1.0)
