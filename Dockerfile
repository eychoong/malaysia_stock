# Dockerfile for custom Airflow image with all pipeline dependencies
# Base: Official Airflow 2.9 image
# Additions: Playwright (Chromium), pdfplumber, PyMuPDF, yfinance, etc.

ARG AIRFLOW_VERSION=2.9.3
FROM apache/airflow:${AIRFLOW_VERSION}-python3.11

USER root

# ── System dependencies for Playwright (Chromium) ──────────────────────────
RUN apt-get update && apt-get install -y --no-install-recommends \
    # Chromium runtime deps
    libnss3 \
    libnspr4 \
    libatk1.0-0 \
    libatk-bridge2.0-0 \
    libcups2 \
    libdrm2 \
    libxkbcommon0 \
    libxcomposite1 \
    libxdamage1 \
    libxfixes3 \
    libxrandr2 \
    libgbm1 \
    libasound2 \
    libpango-1.0-0 \
    libcairo2 \
    # PDF dependencies
    libmupdf-dev \
    # Utilities
    curl \
    wget \
    && rm -rf /var/lib/apt/lists/*

USER airflow

# ── Python dependencies ─────────────────────────────────────────────────────
COPY docker/airflow/requirements.txt /tmp/airflow_requirements.txt
RUN pip install --no-cache-dir -r /tmp/airflow_requirements.txt

# ── Install Playwright browsers ─────────────────────────────────────────────
RUN playwright install chromium --with-deps || true

# ── Copy pipeline package into the image ────────────────────────────────────
COPY malaysia_stock/ /opt/airflow/malaysia_stock/
COPY run_pipeline.py /opt/airflow/run_pipeline.py
COPY malaysia_stock/tickers.yaml /opt/airflow/malaysia_stock/tickers.yaml

WORKDIR /opt/airflow
