"""
Airflow DAG: Fundamentals Pipeline — Metrics 10–14.

Schedule: Daily at 18:00 MYT (10:00 UTC) on weekdays, after Bursa market close.
Source: yfinance (quarterly financials + cashflow)

Tasks:
    1. fetch_and_store_fundamentals  — Runs YFinanceExtractor for all tickers
"""
from __future__ import annotations

from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator

_DEFAULT_ARGS = {
    "owner": "malaysia_stock",
    "depends_on_past": False,
    "email_on_failure": False,
    "email_on_retry": False,
    "retries": 2,
    "retry_delay": timedelta(minutes=10),
}

with DAG(
    dag_id="fundamentals_pipeline",
    description="Extract fundamental trend metrics (10–14) for all Bursa tickers via yfinance",
    default_args=_DEFAULT_ARGS,
    schedule_interval="0 10 * * 1-5",  # 18:00 MYT = 10:00 UTC
    start_date=datetime(2025, 1, 1),
    catchup=False,
    tags=["malaysia_stock", "fundamentals", "yfinance"],
    max_active_runs=1,
) as dag:

    def run_fundamentals_task(**context):
        from malaysia_stock.pipeline.runner import run_fundamentals
        from malaysia_stock.utils.logging import configure_logging
        configure_logging("INFO")

        cache = run_fundamentals()

        # Push yfinance cache to XCom for valuation DAG
        context["ti"].xcom_push(key="yfinance_cache_size", value=len(cache))
        return {"tickers_processed": len(cache)}

    fetch_fundamentals = PythonOperator(
        task_id="fetch_and_store_fundamentals",
        python_callable=run_fundamentals_task,
        execution_timeout=timedelta(hours=2),
    )
