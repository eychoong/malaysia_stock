"""
Money Flow Parser — Metrics 6–9.

Transforms BursaExtractor + WarrantIVExtractor outputs into
MoneyFlow model dicts.
"""
from __future__ import annotations

from datetime import date

from malaysia_stock.utils.logging import get_logger

logger = get_logger(__name__)


def parse_money_flow(
    bursa_raw: dict,
    warrant_raw: dict,
    ticker_id: int,
) -> dict | None:
    """
    Merge Bursa announcement data (metrics 6, 7, 8) with
    warrant IV data (metric 9) into a MoneyFlow row.

    Returns None only if ALL inputs are empty.
    """
    if not bursa_raw and not warrant_raw:
        return None

    as_of_date = (
        bursa_raw.get("as_of_date")
        or warrant_raw.get("as_of_date")
        or date.today()
    )

    return {
        "ticker_id": ticker_id,
        "as_of_date": as_of_date,
        # Metrics 6, 7, 8 from Bursa
        "inst_net_flow": bursa_raw.get("inst_net_flow"),
        "inst_flow_to_mktcap": bursa_raw.get("inst_flow_to_mktcap"),
        "insider_net_trading": bursa_raw.get("insider_net_trading"),
        # Metric 9 from warrant extractor
        "options_iv_rank": warrant_raw.get("options_iv_rank"),
        # Audit
        "announcement_count": bursa_raw.get("announcement_count"),
        "announcement_ids": bursa_raw.get("announcement_ids"),
        "warrant_ticker": warrant_raw.get("warrant_ticker"),
    }
