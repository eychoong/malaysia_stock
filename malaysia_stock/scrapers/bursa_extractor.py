"""
Bursa Malaysia Announcements Extractor — Metrics 6, 7, 8.

Uses Playwright to scrape the Bursa Malaysia company announcement portal
(JS-rendered, requires a real browser).

Source: https://www.bursamalaysia.com/market_information/announcements/company_announcement

Filters:
    - Category "substantial-shareholding"  → Metrics 6 (Inst_Net_Flow), 7 (Inst_Flow_to_MktCap)
    - Category "director-interest"         → Metric 8 (Insider_Net_Trading)

Strategy:
    1. Navigate to Bursa announcement portal with stock code + category filter
    2. Extract announcement rows (date, title, PDF link)
    3. Download PDFs for the target date range (default: last 90 days)
    4. Parse PDFs using pdf_extractor to extract shareholding changes
    5. Aggregate into net flow figures

Known institutional investors tracked for metric 6/7:
    EPF (Employees Provident Fund)
    PNB / Amanah Saham
    KWAP (Retirement Fund Inc)
    Tabung Haji
    LTAT (Armed Forces Fund)
    SOCSO / PERKESO
"""
from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta
from typing import Any

from malaysia_stock import config
from malaysia_stock.utils.logging import get_logger

logger = get_logger(__name__)

# Bursa Malaysia announcement portal URL
_BURSA_ANNOUNCEMENTS_URL = (
    "https://www.bursamalaysia.com/market_information/announcements/company_announcement"
)

# Known Malaysian institutional investors (used to classify "institutional" vs "insider")
INSTITUTIONAL_NAMES = {
    "employees provident fund", "epf", "kwsp",
    "permodalan nasional berhad", "pnb", "amanah saham",
    "kumpulan wang persaraan", "kwap",
    "lembaga tabung haji", "tabung haji",
    "lembaga tabung angkatan tentera", "ltat",
    "socso", "perkeso",
    "khazanah nasional",
    "valuecap",
}

# Announcement category codes on Bursa portal
CATEGORY_SUBSTANTIAL = "substantial-shareholding"
CATEGORY_DIRECTOR = "changes-in-director-interest"


class BursaExtractor:
    """
    Playwright-based scraper for Bursa Malaysia announcement portal.
    Extracts shareholding changes and insider trading announcements.
    """

    def __init__(self) -> None:
        self.logger = get_logger(__name__)
        self._headless = config.PLAYWRIGHT_HEADLESS
        self._browser_type = config.PLAYWRIGHT_BROWSER

    async def fetch_async(
        self,
        symbol: str,
        bursa_code: str,
        market_cap: float | None = None,
        days_lookback: int = 90,
        **kwargs: Any,
    ) -> dict:
        """
        Async entry point — fetch money flow metrics for a symbol.

        Args:
            symbol:       Full symbol e.g. "1155.KL"
            bursa_code:   4-digit Bursa code e.g. "1155"
            market_cap:   Current market cap in MYR (for metric 7 ratio)
            days_lookback: How many calendar days of announcements to scan

        Returns:
            dict with money_flow model fields
        """
        from playwright.async_api import async_playwright

        self.logger.info("bursa_fetch_start", symbol=symbol, days=days_lookback)
        cutoff_date = date.today() - timedelta(days=days_lookback)

        async with async_playwright() as pw:
            browser = await getattr(pw, self._browser_type).launch(
                headless=self._headless,
                args=[
                    "--disable-blink-features=AutomationControlled",
                    "--no-sandbox",
                ],
            )
            context = await browser.new_context(
                viewport={"width": 1280, "height": 900},
                user_agent=(
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/120.0.0.0 Safari/537.36"
                ),
                locale="en-US",
            )
            page = await context.new_page()

            try:
                # ── Institutional: Substantial Shareholding ─────────────
                institutional_announcements = await self._scrape_announcements(
                    page, bursa_code, CATEGORY_SUBSTANTIAL, cutoff_date
                )

                # ── Insider: Director Interest Changes ──────────────────
                insider_announcements = await self._scrape_announcements(
                    page, bursa_code, CATEGORY_DIRECTOR, cutoff_date
                )

            finally:
                await browser.close()

        # Get fallback price from yfinance if available
        fallback_price = None
        try:
            import yfinance as yf
            ticker_obj = yf.Ticker(symbol)
            fallback_price = ticker_obj.fast_info.get("lastPrice")
            self.logger.debug("retrieved_fallback_price", symbol=symbol, price=fallback_price)
        except Exception as exc:
            self.logger.debug("failed_to_retrieve_fallback_price", symbol=symbol, error=str(exc))

        # ── Parse PDFs/HTML ─────────────────────────────────────────────
        from malaysia_stock.scrapers.pdf_extractor import PDFExtractor
        pdf_ext = PDFExtractor()

        inst_flows = []
        for ann in institutional_announcements:
            ann_id = ann.get("id")
            # Construct direct HTML view URL to bypass Cloudflare 403 on PDF downloads
            target_url = f"https://disclosure.bursamalaysia.com/FileAccess/viewHtml?e={ann_id}" if ann_id else ann["pdf_url"]
            parsed = pdf_ext.parse_substantial_shareholding(
                target_url, ann["date"], symbol, fallback_price=fallback_price
            )
            if parsed:
                inst_flows.append(parsed)

        insider_flows = []
        for ann in insider_announcements:
            ann_id = ann.get("id")
            target_url = f"https://disclosure.bursamalaysia.com/FileAccess/viewHtml?e={ann_id}" if ann_id else ann["pdf_url"]
            parsed = pdf_ext.parse_director_interest(
                target_url, ann["date"], symbol, fallback_price=fallback_price
            )
            if parsed:
                insider_flows.append(parsed)

        return self._aggregate_flows(
            inst_flows=inst_flows,
            insider_flows=insider_flows,
            market_cap=market_cap,
            announcement_ids=[a.get("id", "") for a in institutional_announcements + insider_announcements],
        )

    def fetch(self, symbol: str, bursa_code: str, market_cap: float | None = None, **kwargs) -> dict:
        """Sync wrapper for use in non-async contexts (Airflow tasks)."""
        return asyncio.run(self.fetch_async(symbol, bursa_code, market_cap, **kwargs))

    # ------------------------------------------------------------------
    # Playwright scraping logic
    # ------------------------------------------------------------------

    async def _select2_option(self, page, container_id: str, search_text: str) -> None:
        """Helper to interact with Select2 dropdowns on the page."""
        await page.click(f'span[aria-labelledby="{container_id}"]')
        await page.wait_for_timeout(500)
        await page.locator("input.select2-search__field").fill(search_text)
        await page.wait_for_timeout(1500)
        options = page.locator(".select2-results__option")
        if await options.count() > 0:
            await options.first.click()
        await page.wait_for_timeout(500)

    async def _scrape_announcements(
        self,
        page,
        bursa_code: str,
        category: str,
        cutoff_date: date,
    ) -> list[dict]:
        """
        Navigate to Bursa announcements portal and extract announcement metadata.

        Returns list of dicts: {date, title, pdf_url, id}
        """
        self.logger.info("scraping_announcements", code=bursa_code, category=category)

        # Build URL with query parameters
        await page.goto(_BURSA_ANNOUNCEMENTS_URL, wait_until="load", timeout=30000)
        await page.wait_for_timeout(2000)

        # 1. Select Company: bursa_code
        try:
            await self._select2_option(page, "select2-inCompany-container", bursa_code)
        except Exception as exc:
            self.logger.warning("stock_filter_interaction_failed", code=bursa_code, error=str(exc))

        # 2. Select Main Category: "Changes in Shareholdings"
        try:
            await self._select2_option(page, "select2-inMarket-container", "Changes in Shareholdings")
        except Exception as exc:
            self.logger.warning("category_filter_failed", category=category, error=str(exc))

        # 3. Expand the Search Filter collapse to show Sub Category and Select Sub Category
        try:
            sub_query = "Sub. S-hldr" if category == CATEGORY_SUBSTANTIAL else "Director's Interest"
            self.logger.debug("expanding_filter_panel_for_sub_category")
            await page.click("button.collapseSearchBtn")
            await page.wait_for_timeout(1000)
            await self._select2_option(page, "select2-inTopStock-container", sub_query)
        except Exception as exc:
            self.logger.warning("subcategory_filter_failed", category=category, error=str(exc))

        # 4. Click Search Button: .form-submit-btn
        try:
            await page.click('.form-submit-btn')
            # Wait for table to load
            await page.wait_for_selector('#table-announcements tbody tr:not(:has-text("Loading..."))', timeout=15000)
        except Exception as exc:
            self.logger.warning("search_submit_failed", error=str(exc))

        # ── Extract announcement rows ─────────────────────────────────
        announcements = []
        try:
            rows = await page.query_selector_all("#table-announcements tbody tr")

            for row in rows:
                ann = await self._extract_row(row, cutoff_date)
                if ann is None:
                    break  # Rows are date-sorted; stop at cutoff
                if ann:
                    announcements.append(ann)

        except Exception as exc:
            self.logger.error("row_extraction_failed", error=str(exc))

        self.logger.info(
            "announcements_found",
            code=bursa_code,
            category=category,
            count=len(announcements),
        )
        return announcements

    async def _extract_row(self, row, cutoff_date: date) -> dict | None:
        """
        Extract announcement metadata from a table row.

        Returns:
            dict if valid announcement within cutoff,
            None if before cutoff (signal to stop),
            {} if row is invalid/header.
        """
        try:
            cells = await row.query_selector_all("td")
            if len(cells) < 3:
                return {}

            # Date is typically in the 2nd cell (col index 1)
            date_text = await cells[1].inner_text()
            ann_date = self._parse_bursa_date(date_text.strip())
            if ann_date is None:
                return {}
            if ann_date < cutoff_date:
                return None  # Past cutoff — signal caller to stop

            # Title in 3rd cell
            title = await cells[2].inner_text()

            # PDF link — look for <a> tag in the row
            pdf_link_el = await row.query_selector("a[href*='.pdf'], a[href*='/market_information/announcements/']")
            pdf_url = ""
            ann_id = ""
            if pdf_link_el:
                pdf_url = await pdf_link_el.get_attribute("href") or ""
                # Extract announcement ID from URL query string
                if "announcement_id=" in pdf_url:
                    ann_id = pdf_url.split("announcement_id=")[-1].split("&")[0]
                elif "id=" in pdf_url:
                    ann_id = pdf_url.split("id=")[-1].split("&")[0]

            return {
                "date": ann_date,
                "title": title.strip(),
                "pdf_url": pdf_url if pdf_url.startswith("http") else f"https://www.bursamalaysia.com{pdf_url}",
                "id": ann_id,
            }
        except Exception as exc:
            self.logger.debug("row_parse_error", error=str(exc))
            return {}

    # ------------------------------------------------------------------
    # Aggregation
    # ------------------------------------------------------------------

    @staticmethod
    def _aggregate_flows(
        inst_flows: list[dict],
        insider_flows: list[dict],
        market_cap: float | None,
        announcement_ids: list[str],
    ) -> dict:
        """Aggregate parsed PDF flows into final money flow metrics."""
        # Metric 6: Institutional net flow (sum of all institutional transactions)
        inst_net_flow = sum(f.get("net_flow_myr") or 0 for f in inst_flows) or None

        # Metric 7: Flow-to-market-cap ratio
        inst_flow_to_mktcap = None
        if inst_net_flow is not None and market_cap and market_cap > 0:
            inst_flow_to_mktcap = inst_net_flow / market_cap

        # Metric 8: Insider net trading
        insider_net_trading = sum(f.get("net_flow_myr") or 0 for f in insider_flows) or None

        return {
            "as_of_date": date.today(),
            "inst_net_flow": inst_net_flow,
            "inst_flow_to_mktcap": inst_flow_to_mktcap,
            "insider_net_trading": insider_net_trading,
            "announcement_count": len(inst_flows) + len(insider_flows),
            "announcement_ids": ",".join(str(i) for i in announcement_ids if i),
        }

    # ------------------------------------------------------------------
    # Utility helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _parse_bursa_date(text: str) -> date | None:
        """Parse Bursa date formats: '23 May 2025', '23/05/2025', '2025-05-23'."""
        for fmt in ("%d %b %Y", "%d %B %Y", "%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"):
            try:
                return datetime.strptime(text.strip(), fmt).date()
            except ValueError:
                continue
        return None

    @staticmethod
    def _category_label(category: str) -> str:
        """Map internal category code to Bursa portal dropdown label."""
        labels = {
            CATEGORY_SUBSTANTIAL: "Changes in Substantial Shareholding",
            CATEGORY_DIRECTOR: "Changes in Director's Interest",
        }
        return labels.get(category, category)
