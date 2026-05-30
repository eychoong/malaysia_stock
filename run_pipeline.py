#!/usr/bin/env python3
"""
Malaysia Stock Pipeline — CLI Entry Point.

Usage:
    python run_pipeline.py --category fundamentals
    python run_pipeline.py --category valuation
    python run_pipeline.py --category surprises
    python run_pipeline.py --category money_flow
    python run_pipeline.py --category forward_looking
    python run_pipeline.py --category all
    python run_pipeline.py --category fundamentals,valuation  # comma-separated

Options:
    --tickers   Path to custom tickers YAML (default: malaysia_stock/tickers.yaml)
    --log-level DEBUG | INFO | WARNING (default: INFO)
    --init-db   Create database tables before running (run once)
"""
import argparse
import sys
from pathlib import Path

from malaysia_stock.utils.logging import configure_logging, get_logger


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Malaysia Stock Financial Data Pipeline",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--category",
        default="fundamentals",
        help=(
            "Pipeline category to run: fundamentals | valuation | surprises | "
            "money_flow | forward_looking | all"
        ),
    )
    parser.add_argument(
        "--tickers",
        default=None,
        help="Path to custom tickers YAML file",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
    )
    parser.add_argument(
        "--init-db",
        action="store_true",
        help="Create all database tables before running",
    )
    parser.add_argument(
        "--days-lookback",
        type=int,
        default=90,
        help="Days of Bursa announcements to scan (money_flow phase only)",
    )

    args = parser.parse_args()
    configure_logging(args.log_level)
    logger = get_logger("cli")

    tickers_file = Path(args.tickers) if args.tickers else None

    # ── Initialize DB tables ────────────────────────────────────────────
    if args.init_db:
        logger.info("init_db_start")
        from malaysia_stock.models import create_all
        create_all()
        logger.info("init_db_complete")

    # ── Run selected categories ─────────────────────────────────────────
    categories = (
        ["fundamentals", "valuation", "surprises", "money_flow", "forward_looking"]
        if args.category == "all"
        else [c.strip() for c in args.category.split(",")]
    )

    yfinance_cache = None  # Share across fundamentals → valuation if both run

    for category in categories:
        logger.info("pipeline_category_start", category=category)
        try:
            if category == "fundamentals":
                from malaysia_stock.pipeline.runner import run_fundamentals
                yfinance_cache = run_fundamentals(tickers_file)

            elif category == "valuation":
                from malaysia_stock.pipeline.runner import run_valuation
                run_valuation(yfinance_cache=yfinance_cache, tickers_file=tickers_file)

            elif category == "surprises":
                from malaysia_stock.pipeline.runner import run_surprises
                run_surprises(tickers_file)

            elif category == "money_flow":
                from malaysia_stock.pipeline.runner import run_money_flow
                run_money_flow(tickers_file, days_lookback=args.days_lookback)

            elif category == "forward_looking":
                from malaysia_stock.pipeline.runner import run_forward_looking
                run_forward_looking(tickers_file)

            else:
                logger.error("unknown_category", category=category)
                sys.exit(1)

            logger.info("pipeline_category_complete", category=category)

        except KeyboardInterrupt:
            logger.warning("pipeline_interrupted", category=category)
            sys.exit(130)
        except Exception as exc:
            logger.error("pipeline_category_failed", category=category, error=str(exc))
            raise


if __name__ == "__main__":
    main()
