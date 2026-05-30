"""
Airflow DAG: Money Flow Pipeline — Metrics 6–9.

Schedule: Weekdays at 20:00 MYT (12:00 UTC), after Bursa announcements portal updates.

Sources:
    Metrics 6, 7, 8: Bursa Malaysia Announcements Portal (Playwright)
    Metric 9:        Macquarie Warrants (warrants.com.my, Playwright XHR intercept)

Note: This is the most resource-intensive DAG due to browser automation.
Each ticker may take 30–120 seconds of Playwright time.
Total runtime for 24 tickers: ~60 minutes.

Tasks:
    1. scrape_bursa_announcements   — Playwright: substantial shareholding + director interest
    2. scrape_warrant_iv            — Playwright: warrant implied volatility
    (Both are handled inside run_money_flow() for simplicity)
"""
from __future__ import annotations

from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator

_DEFAULT_ARGS = {
    "owner": "malaysia_stock",
    "depends_on_past": False,
    "email_on_failure": False,
    "retries": 1,  # Playwright failures may need manual inspection
    "retry_delay": timedelta(minutes=20),
}

with DAG(
    dag_id="money_flow_pipeline",
    description="Extract money flow metrics (6–9) via Playwright: Bursa announcements + warrant IV",
    default_args=_DEFAULT_ARGS,
    schedule_interval="0 12 * * 1-5",  # 20:00 MYT = 12:00 UTC
    start_date=datetime(2025, 1, 1),
    catchup=False,
    tags=["malaysia_stock", "money_flow", "playwright"],
    max_active_runs=1,
) as dag:

    def run_money_flow_task(**context):
        from malaysia_stock.pipeline.runner import run_money_flow
        from malaysia_stock.utils.logging import configure_logging
        configure_logging("INFO")
        run_money_flow(days_lookback=90)

    scrape_money_flow = PythonOperator(
        task_id="scrape_and_store_money_flow",
        python_callable=run_money_flow_task,
        execution_timeout=timedelta(hours=4),  # Allow for browser automation slowness
        # Playwright requires a display in some envs — handled via docker-compose Xvfb
        env_vars={"PLAYWRIGHT_HEADLESS": "true"},
    )
