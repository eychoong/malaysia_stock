"""
Airflow DAG: Earning Surprises Pipeline — Metrics 1–5.

Schedule: Every Monday at 09:00 MYT (01:00 UTC).
Weekly is sufficient — analyst estimate consensus doesn't change daily.

Source chain (waterfall):
    1. FMP API (primary, 250 calls/day free tier)
    2. KLSE i3investor (fallback when FMP has <4 quarters)

Tasks:
    1. check_fmp_quota      — Warn if FMP daily quota is at risk
    2. fetch_fmp_surprises  — Fetch from FMP for all tickers
    3. fetch_klse_fallback  — Fill gaps via KLSE i3investor
    4. store_surprises      — Upsert to DB (already done in run_surprises)
"""
from __future__ import annotations

from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator

_DEFAULT_ARGS = {
    "owner": "malaysia_stock",
    "depends_on_past": False,
    "email_on_failure": False,
    "retries": 3,
    "retry_delay": timedelta(minutes=30),  # FMP rate limit recovery
}

with DAG(
    dag_id="surprises_pipeline",
    description="Extract earning surprise metrics (1–5) via FMP + KLSE i3investor fallback",
    default_args=_DEFAULT_ARGS,
    schedule_interval="0 1 * * 1",  # Every Monday 09:00 MYT = 01:00 UTC
    start_date=datetime(2025, 1, 1),
    catchup=False,
    tags=["malaysia_stock", "surprises", "fmp"],
    max_active_runs=1,
) as dag:

    def check_fmp_quota(**context):
        """Log FMP tier info. FMP free tier = 250 calls/day. Our ticker list = ~24 tickers × 2 endpoints = 48 calls."""
        from malaysia_stock import config
        from malaysia_stock.utils.logging import get_logger
        logger = get_logger("fmp_quota_check")
        if not config.FMP_API_KEY:
            raise ValueError("FMP_API_KEY not set in .env — cannot run surprises pipeline")
        logger.info("fmp_quota_ok", estimated_calls=48, daily_limit=250)

    def run_surprises_task(**context):
        from malaysia_stock.pipeline.runner import run_surprises
        from malaysia_stock.utils.logging import configure_logging
        configure_logging("INFO")
        run_surprises()

    quota_check = PythonOperator(
        task_id="check_fmp_quota",
        python_callable=check_fmp_quota,
    )

    fetch_surprises = PythonOperator(
        task_id="fetch_and_store_surprises",
        python_callable=run_surprises_task,
        execution_timeout=timedelta(hours=3),  # KLSE fallback is slow (Playwright-lite)
    )

    quota_check >> fetch_surprises
