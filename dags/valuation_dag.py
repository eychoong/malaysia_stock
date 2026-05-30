"""
Airflow DAG: Valuation Pipeline — Metrics 15–18.

Schedule: Daily at 19:00 MYT (11:00 UTC) on weekdays.
Runs 1 hour AFTER fundamentals_dag to ensure fresh market cap data.

Tasks:
    1. fetch_and_store_valuation — Runs valuation parser with sector peer grouping
"""
from __future__ import annotations

from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator
from airflow.sensors.external_task import ExternalTaskSensor

_DEFAULT_ARGS = {
    "owner": "malaysia_stock",
    "depends_on_past": False,
    "email_on_failure": False,
    "retries": 2,
    "retry_delay": timedelta(minutes=15),
}

with DAG(
    dag_id="valuation_pipeline",
    description="Compute valuation safety margin metrics (15–18) with sector peer comparison",
    default_args=_DEFAULT_ARGS,
    schedule_interval="0 11 * * 1-5",  # 19:00 MYT = 11:00 UTC
    start_date=datetime(2025, 1, 1),
    catchup=False,
    tags=["malaysia_stock", "valuation"],
    max_active_runs=1,
) as dag:

    # Wait for fundamentals to complete today
    wait_for_fundamentals = ExternalTaskSensor(
        task_id="wait_for_fundamentals",
        external_dag_id="fundamentals_pipeline",
        external_task_id="fetch_and_store_fundamentals",
        allowed_states=["success"],
        failed_states=["failed", "skipped"],
        timeout=3600,  # 1 hour
        poke_interval=120,
        mode="reschedule",
    )

    def run_valuation_task(**context):
        from malaysia_stock.pipeline.runner import run_valuation
        from malaysia_stock.utils.logging import configure_logging
        configure_logging("INFO")
        # Re-fetch yfinance data (can't pass large XCom dict between DAGs)
        run_valuation(yfinance_cache=None)

    fetch_valuation = PythonOperator(
        task_id="fetch_and_store_valuation",
        python_callable=run_valuation_task,
        execution_timeout=timedelta(hours=2),
    )

    wait_for_fundamentals >> fetch_valuation
