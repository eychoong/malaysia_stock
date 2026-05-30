"""
Airflow DAG: Forward-Looking Pipeline — Metrics 19–21.

Schedule: Quarterly — 1st of every 3rd month at 00:00 UTC.
Matches Malaysian quarterly reporting cycle (Q1: Mar, Q2: Jun, Q3: Sep, Q4: Dec).

Source: Bursa Malaysia quarterly PDF reports
Method: pdfplumber keyword extraction (best-effort)

Tasks:
    1. fetch_forward_looking — Scrape + parse quarterly PDFs, compute peer sentiment
"""
from __future__ import annotations

from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator

_DEFAULT_ARGS = {
    "owner": "malaysia_stock",
    "depends_on_past": False,
    "email_on_failure": False,
    "retries": 2,
    "retry_delay": timedelta(hours=1),
}

with DAG(
    dag_id="forward_looking_pipeline",
    description=(
        "Extract forward-looking metrics (19–21) from Bursa quarterly PDFs. "
        "Best-effort: returns NULL where metrics not found."
    ),
    default_args=_DEFAULT_ARGS,
    # 1st of Mar, Jun, Sep, Dec at 00:00 UTC
    schedule_interval="0 0 1 3,6,9,12 *",
    start_date=datetime(2025, 1, 1),
    catchup=False,
    tags=["malaysia_stock", "forward_looking", "pdf"],
    max_active_runs=1,
) as dag:

    def run_forward_looking_task(**context):
        from malaysia_stock.pipeline.runner import run_forward_looking
        from malaysia_stock.utils.logging import configure_logging
        configure_logging("INFO")
        run_forward_looking()

    fetch_forward_looking = PythonOperator(
        task_id="fetch_and_store_forward_looking",
        python_callable=run_forward_looking_task,
        execution_timeout=timedelta(hours=6),  # PDF downloads can be slow
    )
