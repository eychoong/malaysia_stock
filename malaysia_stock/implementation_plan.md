# Malaysia Stock Financial Pipeline — Implementation Plan

## Overview

Build a production-grade, fully-free Python data pipeline to extract **21 financial metrics** for Bursa Malaysia listed companies, stored in **PostgreSQL** with a **normalized schema** and orchestrated via **Apache Airflow DAGs**.

The project will be restructured as a proper Python package inside `/Users/ianchoong/malaysia_stock/`, replacing the two exploratory scripts.

---

## Source Matrix — Validated & Revised for Bursa Malaysia

> [!IMPORTANT]
> The original source matrix had several risks. The table below reflects validated replacements.

| # | Metric | Source | Method | Risk / Notes |
|---|--------|--------|--------|------|
| 1–5 | Earning Surprises | **FMP API** (primary) → **KLSE Screener XHR** (fallback) | REST API / XHR interception | FMP free tier = 250 calls/day; covers `.KL` tickers for analyst estimates + actuals |
| 6–7 | Inst Net Flow / Flow-to-MktCap | **Bursa Announcements Portal** | Playwright (JS-rendered) + PDF parsing | Filter `category=substantial-shareholding` announcements |
| 8 | Insider Net Trading | **Bursa Announcements Portal** | Playwright (JS-rendered) | Filter `category=changes-in-director-interest` |
| 9 | Options IV Rank | **warrants.com.my** (Macquarie) | XHR/JSON API interception | Structured warrant IV as proxy; may need session cookie |
| 10–14 | Fundamental Trends | **yfinance** (primary) | `yf.Ticker("XXXX.KL")` | `.quarterly_financials` and `.cashflow` reliably return data |
| 15–18 | Valuation Safety Margin | **yfinance** + **FMP API** | REST + computed | Forward PE from FMP analyst estimates; PS/PEG computed from yfinance data |
| 19–21 | Alternative / Forward-Looking | **Bursa PDF announcements** | `pdfplumber` keyword extraction | Best-effort; NULL if not found |

---

## Decisions Summary (from grilling session)

| Decision | Choice |
|----------|--------|
| Database | **PostgreSQL** via SQLAlchemy 2.x |
| Schema | **Normalized** — 5 category tables + 1 ticker master table |
| History | **Per-ticker, per-quarter snapshots** (immutable, append-only rows) |
| Package structure | `malaysia_stock/` Python package with `scrapers/`, `models/`, `pipeline/`, `dags/` |
| Scheduler | **Apache Airflow** DAGs |
| Company scope | Config-file curated list (`tickers.yaml`) |
| FMP API | Use as **supplement/fallback**, key from `fmp.py` |
| Forward-looking (19–21) | **Best-effort** NULL-safe parsing |
| Build order | Fundamentals first → Valuations → Earnings Surprises → Money Flow → Forward-Looking |
| Earnings fallback | **KLSE Screener** XHR interception |

---

## Proposed Repository Structure

```
malaysia_stock/
├── malaysia_stock/               # Main Python package
│   ├── __init__.py
│   ├── config.py                 # DB URL, API keys, settings loaded from .env
│   ├── tickers.yaml              # Curated list of Bursa tickers to track
│   │
│   ├── models/                   # SQLAlchemy ORM models
│   │   ├── __init__.py
│   │   ├── base.py               # DeclarativeBase + engine setup
│   │   ├── ticker.py             # Ticker master table
│   │   ├── earning_surprises.py  # Metrics 1–5
│   │   ├── money_flow.py         # Metrics 6–9
│   │   ├── fundamentals.py       # Metrics 10–14
│   │   ├── valuation.py          # Metrics 15–18
│   │   └── forward_looking.py    # Metrics 19–21
│   │
│   ├── scrapers/                 # Extractor classes
│   │   ├── __init__.py
│   │   ├── base.py               # BaseExtractor with headers, rate-limiting, retry logic
│   │   ├── yfinance_extractor.py # Fundamentals + valuation from yfinance
│   │   ├── fmp_extractor.py      # FMP API for analyst estimates
│   │   ├── klse_extractor.py     # KLSE Screener XHR interception (BS4 + requests)
│   │   ├── bursa_extractor.py    # Playwright for Bursa announcements portal
│   │   ├── warrant_extractor.py  # warrants.com.my IV scraping
│   │   └── pdf_extractor.py      # pdfplumber for quarterly PDF parsing
│   │
│   ├── parsers/                  # Data cleaning & metric computation
│   │   ├── __init__.py
│   │   ├── fundamentals_parser.py
│   │   ├── surprises_parser.py
│   │   ├── money_flow_parser.py
│   │   ├── valuation_parser.py
│   │   └── pdf_parser.py
│   │
│   ├── pipeline/                 # Orchestration logic
│   │   ├── __init__.py
│   │   └── runner.py             # Callable pipeline functions used by Airflow tasks
│   │
│   └── utils/
│       ├── __init__.py
│       ├── logging.py
│       └── db.py                 # Session management, upsert helpers
│
├── dags/                         # Airflow DAG definitions
│   ├── fundamentals_dag.py       # Daily: metrics 10–14
│   ├── valuation_dag.py          # Daily: metrics 15–18
│   ├── surprises_dag.py          # Quarterly: metrics 1–5
│   ├── money_flow_dag.py         # Weekly: metrics 6–9
│   └── forward_looking_dag.py    # Quarterly: metrics 19–21
│
├── migrations/                   # Alembic DB migrations
│   └── ...
│
├── tests/                        # Unit + integration tests
│   ├── test_yfinance_extractor.py
│   ├── test_fmp_extractor.py
│   └── test_parsers.py
│
├── .env.example                  # Environment variable template
├── requirements.txt
├── alembic.ini
├── setup.py / pyproject.toml
└── run_pipeline.py               # CLI entry point (wraps pipeline runner)
```

---

## Proposed Changes

### Component 1: Configuration & Setup

#### [NEW] `malaysia_stock/config.py`
Loads `.env` for `DATABASE_URL`, `FMP_API_KEY`. Reads `tickers.yaml`. Central settings object.

#### [NEW] `malaysia_stock/tickers.yaml`
Curated list of Bursa tickers in `XXXX.KL` format. Includes sector metadata for peer comparison (metric 15: `Forward_PE_vs_Peers`).

#### [NEW] `requirements.txt`
```
sqlalchemy>=2.0
psycopg2-binary
alembic
yfinance>=0.2
requests
beautifulsoup4
playwright
pdfplumber
pandas
python-dotenv
apache-airflow>=2.8
pyyaml
tenacity          # retry logic
fake-useragent    # UA rotation
```

---

### Component 2: Database Models (PostgreSQL / SQLAlchemy)

All tables share a composite primary key `(ticker_id, as_of_date)` for per-quarter snapshots.

#### [NEW] `malaysia_stock/models/base.py`
`DeclarativeBase`, engine factory, `create_all()` helper.

#### [NEW] `malaysia_stock/models/ticker.py`
```sql
CREATE TABLE tickers (
    id          SERIAL PRIMARY KEY,
    symbol      VARCHAR(20) UNIQUE NOT NULL,  -- e.g. "1155.KL"
    name        VARCHAR(200),
    sector      VARCHAR(100),
    market_cap  NUMERIC,
    updated_at  TIMESTAMP
);
```

#### [NEW] `malaysia_stock/models/earning_surprises.py`
```sql
CREATE TABLE earning_surprises (
    id                   SERIAL PRIMARY KEY,
    ticker_id            INTEGER REFERENCES tickers(id),
    as_of_date           DATE NOT NULL,           -- quarter end date
    rev_beat_rate_8q     NUMERIC(5,4),            -- 0.00–1.00
    eps_beat_rate_8q     NUMERIC(5,4),
    avg_rev_surprise_pct NUMERIC(8,4),
    avg_eps_surprise_pct NUMERIC(8,4),
    consecutive_beats    INTEGER,
    source               VARCHAR(50),             -- 'fmp' | 'klse_screener'
    created_at           TIMESTAMP DEFAULT NOW(),
    UNIQUE (ticker_id, as_of_date)
);
```

#### [NEW] `malaysia_stock/models/money_flow.py`
```sql
CREATE TABLE money_flow (
    id                  SERIAL PRIMARY KEY,
    ticker_id           INTEGER REFERENCES tickers(id),
    as_of_date          DATE NOT NULL,
    inst_net_flow       NUMERIC(18,2),    -- MYR value of net institutional buys
    inst_flow_to_mktcap NUMERIC(8,6),    -- ratio
    insider_net_trading NUMERIC(18,2),   -- MYR value (positive = net buy)
    options_iv_rank     NUMERIC(5,4),    -- 0–1 percentile rank of warrant IV
    created_at          TIMESTAMP DEFAULT NOW(),
    UNIQUE (ticker_id, as_of_date)
);
```

#### [NEW] `malaysia_stock/models/fundamentals.py`
```sql
CREATE TABLE fundamentals (
    id                       SERIAL PRIMARY KEY,
    ticker_id                INTEGER REFERENCES tickers(id),
    as_of_date               DATE NOT NULL,
    rev_yoy_growth           NUMERIC(8,4),
    net_income_yoy_growth    NUMERIC(8,4),
    gross_margin_delta_qoq   NUMERIC(8,4),
    operating_margin_delta_qoq NUMERIC(8,4),
    fcf_yield                NUMERIC(8,4),
    created_at               TIMESTAMP DEFAULT NOW(),
    UNIQUE (ticker_id, as_of_date)
);
```

#### [NEW] `malaysia_stock/models/valuation.py`
```sql
CREATE TABLE valuation (
    id                  SERIAL PRIMARY KEY,
    ticker_id           INTEGER REFERENCES tickers(id),
    as_of_date          DATE NOT NULL,
    forward_pe_vs_peers NUMERIC(8,4),    -- z-score vs sector median
    forward_pe_discount NUMERIC(8,4),    -- % discount to sector forward PE
    forward_ps          NUMERIC(8,4),
    peg_ratio           NUMERIC(8,4),
    created_at          TIMESTAMP DEFAULT NOW(),
    UNIQUE (ticker_id, as_of_date)
);
```

#### [NEW] `malaysia_stock/models/forward_looking.py`
```sql
CREATE TABLE forward_looking (
    id                      SERIAL PRIMARY KEY,
    ticker_id               INTEGER REFERENCES tickers(id),
    as_of_date              DATE NOT NULL,
    high_freq_kpi_beat      BOOLEAN,           -- NULL if not parseable
    backlog_yoy_growth      NUMERIC(8,4),      -- NULL if not reported
    peer_earnings_sentiment NUMERIC(5,4),      -- avg beat rate of sector peers
    pdf_source_url          TEXT,              -- Bursa announcement URL
    created_at              TIMESTAMP DEFAULT NOW(),
    UNIQUE (ticker_id, as_of_date)
);
```

---

### Component 3: Scrapers

#### [NEW] `malaysia_stock/scrapers/base.py`
- `BaseExtractor` class with `requests.Session`
- User-agent rotation via `fake-useragent`
- `tenacity` retry decorator (3 retries, exponential backoff)
- Random sleep `1.5–4.5s` between requests

#### [NEW] `malaysia_stock/scrapers/yfinance_extractor.py`
**Metrics: 10, 11, 12, 13, 14, 17, 18**

Key yfinance calls:
```python
ticker = yf.Ticker("1155.KL")
ticker.quarterly_financials      # Revenue, Gross Profit, Operating Income
ticker.quarterly_cashflow        # FreeCashFlow
ticker.info                      # marketCap, trailingPE, priceToSalesTrailingTwelveMonths
```

Computed metrics:
- `Rev_YoY_Growth` = (Q_n Revenue - Q_{n-4} Revenue) / |Q_{n-4} Revenue|
- `Net_Income_YoY_Growth` = same pattern on Net Income
- `Gross_Margin_Delta_QoQ` = gross_margin_Q_n - gross_margin_Q_{n-1}
- `Operating_Margin_Delta_QoQ` = op_margin_Q_n - op_margin_Q_{n-1}
- `FCF_Yield` = FreeCashFlow (TTM) / MarketCap
- `Forward_PS` = MarketCap / Revenue (TTM)
- `PEG_Ratio` = TrailingPE / EPS_Growth_Rate (5yr)

#### [NEW] `malaysia_stock/scrapers/fmp_extractor.py`
**Metrics: 1, 2, 3, 4, 5, 15, 16**

FMP endpoints:
```
GET /api/v3/analyst-estimates/{symbol}?apikey={key}   → revenue/EPS estimates by quarter
GET /api/v3/earnings-surprises/{symbol}?apikey={key}  → actuals vs. estimates
```

Computed metrics:
- `Rev_Beat_Rate_8Q` = count(rev_actual > rev_estimate) / 8 (last 8 quarters)
- `EPS_Beat_Rate_8Q` = count(eps_actual > eps_estimate) / 8
- `Avg_Rev_Surprise_Pct` = mean((actual - estimate) / |estimate| × 100)
- `Avg_EPS_Surprise_Pct` = same for EPS
- `Consecutive_Beats` = longest current streak of beats (both rev + EPS)

#### [NEW] `malaysia_stock/scrapers/klse_extractor.py`
**Metrics: 1–5 (fallback when FMP has no data)**

KLSE Screener has undocumented XHR endpoints:
```
GET https://klse.i3investor.com/web/api/financials?code={stock_code}
```
Scrape `<table class="table-financials">` as fallback via BeautifulSoup.

#### [NEW] `malaysia_stock/scrapers/bursa_extractor.py`
**Metrics: 6, 7, 8**

Playwright flow:
1. Navigate to `https://www.bursamalaysia.com/market_information/announcements/company_announcement`
2. Set filters: Stock = `{symbol}`, Category = `substantial-shareholding` (for metrics 6, 7) or `director-interest` (for metric 8)
3. Collect announcement links
4. For each link: download PDF attachment → pass to `pdf_extractor`

CSS selectors (to be verified during implementation):
```python
# Announcement list
await page.wait_for_selector("table.announcement-table tbody tr")
rows = await page.query_selector_all("table.announcement-table tbody tr")

# Date column
date_text = await row.query_selector_eval("td:nth-child(2)", "el => el.innerText")

# PDF link
pdf_link = await row.query_selector_eval("td:last-child a", "el => el.href")
```

#### [NEW] `malaysia_stock/scrapers/warrant_extractor.py`
**Metric: 9 — `Options_IV_Rank`**

Macquarie warrants XHR endpoint (to be intercepted via Playwright network listener):
```
GET https://warrants.com.my/api/warrant-data?underlying={stock_code}
```
Extract current implied volatility, compute IV percentile rank over 52-week range.

#### [NEW] `malaysia_stock/scrapers/pdf_extractor.py`
**Metrics: 6, 7, 8, 19, 20, 21**

- Download PDF from Bursa URL
- Parse with `pdfplumber`
- For metrics 6/7: extract EPF/PNB shareholding % and shares held before/after
- For metric 20 (`Backlog_YoY_Growth`): keyword regex for `order book`, `backlog`, `outstanding orders` + adjacent numeric extraction

---

### Component 4: Airflow DAGs

#### [NEW] `dags/fundamentals_dag.py`
- Schedule: `0 18 * * 1-5` (6pm daily, weekdays after market close)
- Tasks: `fetch_yfinance` → `parse_fundamentals` → `upsert_to_postgres`

#### [NEW] `dags/valuation_dag.py`
- Schedule: `0 18 * * 1-5`
- Depends on fundamentals DAG completing (uses market cap from `ticker` table)

#### [NEW] `dags/surprises_dag.py`
- Schedule: `0 9 * * 1` (Monday morning, weekly — earnings don't change daily)
- Tasks: `fetch_fmp` → `fetch_klse_fallback` → `parse_surprises` → `upsert`

#### [NEW] `dags/money_flow_dag.py`
- Schedule: `0 20 * * 1-5` (after Bursa announcements close)
- Tasks: `launch_playwright` → `scrape_announcements` → `parse_pdfs` → `upsert`

#### [NEW] `dags/forward_looking_dag.py`
- Schedule: `0 0 1 */3 *` (quarterly, 1st of every 3rd month)
- Tasks: `fetch_bursa_pdfs` → `extract_keywords` → `upsert`

---

## Verification Plan

### Phase 1 — Fundamentals (first to implement)
1. Run `python run_pipeline.py --category fundamentals --ticker 1155.KL` 
2. Verify 5 rows inserted into `fundamentals` table with non-null values
3. Cross-check `Rev_YoY_Growth` against Maybank's published Q results

### Phase 2 — FMP Coverage Check
1. Call FMP `earnings-surprises` endpoint for 10 sample tickers
2. Count how many have ≥ 8 quarters of data (determines how often KLSE fallback is needed)

### Phase 3 — Bursa Playwright Test
1. Run Playwright script against Bursa announcements with `--headful` flag
2. Visually verify correct announcement rows are selected
3. Verify PDF download and EPF shareholding % extraction

### Phase 4 — Airflow Integration
1. Start Airflow with `airflow standalone`
2. Trigger each DAG manually
3. Check task logs for errors and database row counts

### Phase 5 — Full pipeline run on 5 tickers
Test tickers: `1155.KL` (Maybank), `5168.KL` (Hartalega), `7113.KL` (IHH), `5347.KL` (Tenaga), `4715.KL` (Genting)

---

## Open Questions

> [!IMPORTANT]
> **Q1: Airflow deployment target** — Are you running Airflow locally on your Mac for development, or do you want to target a cloud deployment (e.g., AWS MWAA, GCP Cloud Composer, Docker Compose)? This affects DAG configuration and database connectivity.

> [!IMPORTANT]  
> **Q2: FMP API key exposure** — The key `zzMbY771q3b4KgEgZlLBcA7tX5CH3Rr5` is currently hardcoded in `fmp.py` (committed to git). Should we move it to `.env` and add `fmp.py` to `.gitignore` as part of this work?

> [!NOTE]
> **Q3: KLSE Screener vs i3investor** — "KLSE Screener" can mean two different sites: `klsescreener.com` or `klse.i3investor.com`. Which one did you mean? I'll verify XHR endpoints for both during Phase 2.

> [!NOTE]
> **Q4: Peer group definition** — Metric 15 (`Forward_PE_vs_Peers`) requires a peer group per ticker. Should peers be defined by **same sector** (from `tickers.yaml`) or do you want to manually define peer lists per company?
