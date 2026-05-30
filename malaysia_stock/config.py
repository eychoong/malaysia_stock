"""
Central configuration for the Malaysia Stock Pipeline.
All settings are loaded from environment variables (via .env).
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

# Load .env from project root (two levels up from this file)
_PROJECT_ROOT = Path(__file__).parent.parent
load_dotenv(_PROJECT_ROOT / ".env")


# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------
DATABASE_URL: str = os.environ.get(
    "DATABASE_URL",
    "postgresql+psycopg2://malaysia_stock:malaysia_stock@localhost:5432/malaysia_stock",
)

# ---------------------------------------------------------------------------
# Financial Modeling Prep API
# ---------------------------------------------------------------------------
FMP_API_KEY: str = os.environ.get("FMP_API_KEY", "")
FMP_BASE_URL: str = "https://financialmodelingprep.com/api/v3"

# ---------------------------------------------------------------------------
# Scraping behaviour
# ---------------------------------------------------------------------------
SCRAPE_DELAY_MIN: float = float(os.environ.get("SCRAPE_DELAY_MIN", "1.5"))
SCRAPE_DELAY_MAX: float = float(os.environ.get("SCRAPE_DELAY_MAX", "4.5"))
MAX_RETRIES: int = int(os.environ.get("MAX_RETRIES", "3"))

# ---------------------------------------------------------------------------
# Playwright
# ---------------------------------------------------------------------------
PLAYWRIGHT_BROWSER: str = os.environ.get("PLAYWRIGHT_BROWSER", "chromium")
PLAYWRIGHT_HEADLESS: bool = os.environ.get("PLAYWRIGHT_HEADLESS", "true").lower() == "true"

# ---------------------------------------------------------------------------
# Tickers config file
# ---------------------------------------------------------------------------
TICKERS_FILE: Path = _PROJECT_ROOT / "malaysia_stock" / "tickers.yaml"

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
PROJECT_ROOT: Path = _PROJECT_ROOT
TMP_DIR: Path = _PROJECT_ROOT / "tmp"
TMP_DIR.mkdir(exist_ok=True)
