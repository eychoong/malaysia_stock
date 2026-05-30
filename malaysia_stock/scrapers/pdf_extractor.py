"""
PDF Extractor — Parses Bursa Malaysia PDF announcements.

Used by:
    - BursaExtractor (metrics 6, 7, 8): Substantial shareholding & director interest forms
    - ForwardLookingExtractor (metrics 19, 20, 21): Quarterly report keyword extraction

Dependencies:
    - pdfplumber: Primary PDF text extraction
    - PyMuPDF (fitz): Fallback for scanned/image PDFs (text layer via pdf2image is out of scope)

Bursa PDF Formats:
    1. Form 29B: Changes in Substantial Shareholding
       - Table: Before/After shares held, share price, transaction value
    2. Form 29C: Changes in Director's Interest
       - Table: Shares acquired/disposed, price per share
    3. Quarterly Reports:
       - Unstructured text. Keywords: "order book", "backlog", "contract", "outstanding orders"
"""
from __future__ import annotations

import re
import tempfile
from datetime import date
from pathlib import Path
from typing import Any

import pdfplumber
import requests

from malaysia_stock.utils.logging import get_logger

logger = get_logger(__name__)

# ── Regex patterns for shareholding forms ──────────────────────────────────
# Matches: "100,000,000 shares" or "100.5 million shares"
_SHARES_PATTERN = re.compile(
    r"([\d,]+(?:\.\d+)?)\s*(?:million|mil|m)?\s*(?:ordinary\s+)?shares?",
    re.IGNORECASE,
)

# Matches price: "RM 5.50" / "MYR5.50" / "RM5.50 per share"
_PRICE_PATTERN = re.compile(
    r"(?:RM|MYR)\s*([\d,]+(?:\.\d+)?)",
    re.IGNORECASE,
)

# Backlog/order book patterns
_BACKLOG_PATTERNS = [
    re.compile(r"(?:order\s+book|backlog|outstanding\s+orders?|unbilled\s+(?:order|contract)s?)"
               r"[^\n]{0,80}?(?:RM|MYR)\s*([\d,]+(?:\.\d+)?)\s*(?:million|bil(?:lion)?|b|m)?",
               re.IGNORECASE),
    re.compile(r"(?:RM|MYR)\s*([\d,]+(?:\.\d+)?)\s*(?:million|bil(?:lion)?|b|m)?"
               r"[^\n]{0,60}?(?:order\s+book|backlog|outstanding\s+orders?)",
               re.IGNORECASE),
]

# KPI guidance / beat patterns
_KPI_BEAT_PATTERNS = [
    re.compile(r"(?:exceeded?|surpass(?:ed)?|above)\s+(?:our\s+)?(?:target|guidance|forecast|KPI)",
               re.IGNORECASE),
    re.compile(r"(?:target|guidance|forecast)\s+(?:of|was)\s+(?:RM|MYR)?[\d,.]+\s+(?:has\s+been\s+)?(?:achieved|met|exceeded?)",
               re.IGNORECASE),
]
_KPI_MISS_PATTERNS = [
    re.compile(r"(?:below|missed?|fell\s+short\s+of)\s+(?:our\s+)?(?:target|guidance|forecast|KPI)",
               re.IGNORECASE),
]

# Malaysian GLC/institutional name patterns (for Form 29B parsing)
INSTITUTIONAL_KEYWORDS = [
    "employees provident fund", "epf", "kwsp",
    "permodalan nasional", "pnb", "amanah saham",
    "kumpulan wang persaraan", "kwap", "retirement fund",
    "lembaga tabung haji", "tabung haji",
    "tabung angkatan tentera", "ltat",
    "socso", "perkeso",
    "khazanah",
    "valuecap",
    "great eastern",
    "employees provident",
]


class PDFExtractor:
    """
    Downloads and parses Bursa Malaysia PDF announcements.
    """

    def __init__(self, download_dir: Path | None = None) -> None:
        self.logger = get_logger(__name__)
        from malaysia_stock import config
        self._download_dir = download_dir or (config.TMP_DIR / "pdfs")
        self._download_dir.mkdir(parents=True, exist_ok=True)
        self._session = requests.Session()
        self._session.headers["User-Agent"] = (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def parse_substantial_shareholding(
        self,
        pdf_url: str,
        ann_date: date,
        symbol: str,
        fallback_price: float | None = None,
    ) -> dict | None:
        """
        Parse a Bursa Form 29B (Changes in Substantial Shareholding).

        Returns dict with:
            entity_name, is_institutional, shares_before, shares_after,
            share_price, net_flow_myr, ann_date
        """
        text = self._get_pdf_text(pdf_url)
        if not text:
            return None

        self.logger.debug("parsing_29b", pdf_url=pdf_url, symbol=symbol)

        entity_name = self._extract_entity_name(text)
        is_inst = self._is_institutional(entity_name)

        # Extract shares before and after change
        shares_before, shares_after = self._extract_shares_before_after(text)
        share_price = self._extract_price(text)

        if shares_before is None or shares_after is None:
            # Fallback for HTML views: extract change amount and calculate shares_before
            acquired, disposed = self._extract_transaction_amounts(text)
            if shares_after is not None and (acquired is not None or disposed is not None):
                change_qty = acquired or disposed or 0
                shares_before = shares_after - change_qty if acquired is not None else shares_after + change_qty
            else:
                return None

        net_shares = shares_after - shares_before  # positive = net buy
        
        # Apply fallback price if no price was parsed from form text
        if share_price is None and fallback_price is not None:
            share_price = fallback_price

        net_flow_myr = None
        if share_price and net_shares is not None:
            net_flow_myr = net_shares * share_price

        return {
            "entity_name": entity_name,
            "is_institutional": is_inst,
            "shares_before": shares_before,
            "shares_after": shares_after,
            "share_price": share_price,
            "net_flow_myr": net_flow_myr,
            "ann_date": ann_date,
            "pdf_url": pdf_url,
        }

    def parse_director_interest(
        self,
        pdf_url: str,
        ann_date: date,
        symbol: str,
        fallback_price: float | None = None,
    ) -> dict | None:
        """
        Parse a Bursa Form 29C (Changes in Director's Interest).

        Returns dict with:
            director_name, shares_acquired, shares_disposed,
            price_per_share, net_flow_myr, ann_date
        """
        text = self._get_pdf_text(pdf_url)
        if not text:
            return None

        self.logger.debug("parsing_29c", pdf_url=pdf_url, symbol=symbol)

        director_name = self._extract_director_name(text)
        acquired, disposed = self._extract_director_transactions(text)
        price = self._extract_price(text)

        # Apply fallback price if no price was parsed
        if price is None and fallback_price is not None:
            price = fallback_price

        net_shares = (acquired or 0) - (disposed or 0)
        net_flow_myr = None
        if price and net_shares != 0:
            net_flow_myr = net_shares * price

        return {
            "director_name": director_name,
            "shares_acquired": acquired,
            "shares_disposed": disposed,
            "share_price": price,
            "net_flow_myr": net_flow_myr,
            "ann_date": ann_date,
            "pdf_url": pdf_url,
        }

    def parse_quarterly_report(
        self,
        pdf_url: str,
        symbol: str,
    ) -> dict:
        """
        Parse a Bursa quarterly report PDF for forward-looking metrics 19–21.

        Returns dict with:
            backlog_value_myr, backlog_raw_text,
            kpi_beat (bool or None), kpi_raw_text
        """
        text = self._get_pdf_text(pdf_url)
        if not text:
            return {"backlog_value_myr": None, "backlog_raw_text": None,
                    "kpi_beat": None, "kpi_raw_text": None}

        backlog_value, backlog_snippet = self._extract_backlog(text)
        kpi_beat, kpi_snippet = self._extract_kpi_beat(text)

        return {
            "backlog_value_myr": backlog_value,
            "backlog_raw_text": backlog_snippet,
            "kpi_beat": kpi_beat,
            "kpi_raw_text": kpi_snippet,
            "pdf_url": pdf_url,
        }

    # ------------------------------------------------------------------
    # PDF Download & Text Extraction
    # ------------------------------------------------------------------

    def _get_pdf_text(self, pdf_url: str) -> str | None:
        """Download PDF or HTML and extract text. Returns None on failure."""
        if not pdf_url:
            return None

        # Download
        try:
            resp = self._session.get(pdf_url, timeout=30, stream=True)
            resp.raise_for_status()

            # Check if content is HTML
            content_type = resp.headers.get("Content-Type", "")
            if "html" in content_type.lower() or pdf_url.endswith(".html") or "viewHtml" in pdf_url:
                from bs4 import BeautifulSoup
                # Parse as HTML
                soup = BeautifulSoup(resp.content, "html.parser")
                for tag in soup.find_all(['tr', 'p', 'div', 'br', 'td', 'th']):
                    tag.append('\n')
                return soup.get_text()

            # Otherwise download to a temp file and parse as PDF
            with tempfile.NamedTemporaryFile(
                suffix=".pdf", dir=self._download_dir, delete=False
            ) as tmp:
                for chunk in resp.iter_content(chunk_size=8192):
                    tmp.write(chunk)
                tmp_path = Path(tmp.name)

        except Exception as exc:
            self.logger.error("pdf_download_failed", url=pdf_url, error=str(exc))
            return None

        # Extract text with pdfplumber
        try:
            text_parts = []
            with pdfplumber.open(tmp_path) as pdf:
                for page in pdf.pages:
                    page_text = page.extract_text()
                    if page_text:
                        text_parts.append(page_text)
            text = "\n".join(text_parts)
            return text if text.strip() else self._fallback_pymupdf(tmp_path)

        except Exception as exc:
            self.logger.error("pdf_parse_failed", url=pdf_url, error=str(exc))
            return self._fallback_pymupdf(tmp_path)

        finally:
            tmp_path.unlink(missing_ok=True)

    @staticmethod
    def _fallback_pymupdf(path: Path) -> str | None:
        """PyMuPDF fallback when pdfplumber fails (e.g. unusual encoding)."""
        try:
            import fitz  # PyMuPDF
            doc = fitz.open(str(path))
            return "\n".join(page.get_text() for page in doc)
        except Exception:
            return None

    # ------------------------------------------------------------------
    # Form 29B: Substantial Shareholding Parsers
    # ------------------------------------------------------------------

    @staticmethod
    def _extract_entity_name(text: str) -> str:
        """
        Extract the name of the entity filing the shareholding change.
        Look for "Name of substantial shareholder" label in the form.
        """
        patterns = [
            r"name\s+of\s+(?:substantial\s+)?shareholder[:\s]+([A-Z][^\n]{3,80})",
            r"Name\s*\n\s*([A-Za-z0-9][^\n]{3,80})",
            r"(?:EPF|PNB|KWAP|Tabung\s+Haji|LTAT|SOCSO)[^\n]{0,20}",
        ]
        for pat in patterns:
            m = re.search(pat, text, re.IGNORECASE)
            if m:
                return m.group(1).strip() if m.lastindex else m.group(0).strip()
        return "Unknown"

    @staticmethod
    def _is_institutional(entity_name: str) -> bool:
        """Check if the entity is a known Malaysian institutional investor."""
        name_lower = entity_name.lower()
        return any(kw in name_lower for kw in INSTITUTIONAL_KEYWORDS)

    @staticmethod
    def _extract_shares_before_after(text: str) -> tuple[float | None, float | None]:
        """
        Extract "shares before" and "shares after" from Form 29B.
        Pattern: "No. of shares before: 1,000,000 / after: 1,050,000"
        """
        before_pattern = re.compile(
            r"(?:before|prior)\s*(?:change|transaction)?[:\s]+([0-9,]+)",
            re.IGNORECASE,
        )
        after_pattern = re.compile(
            r"(?:after|subsequent)\s*(?:change|transaction)?[:\s]+([0-9,]+)",
            re.IGNORECASE,
        )

        before_m = before_pattern.search(text)
        after_m = after_pattern.search(text)

        before = float(before_m.group(1).replace(",", "")) if before_m else None
        after = float(after_m.group(1).replace(",", "")) if after_m else None
        return before, after

    @staticmethod
    def _extract_price(text: str) -> float | None:
        """Extract share transaction price from the PDF text."""
        m = _PRICE_PATTERN.search(text)
        if m:
            try:
                return float(m.group(1).replace(",", ""))
            except ValueError:
                return None
        return None

    @staticmethod
    def _extract_director_name(text: str) -> str:
        """Extract director name from Form 29C."""
        patterns = [
            r"name\s+of\s+director[:\s]+([A-Z][^\n]{3,60})",
            r"Name\s*\n\s*([A-Za-z0-9][^\n]{3,80})",
            r"director[:\s]+([A-Z][A-Z\s]{5,50})",
        ]
        for pat in patterns:
            m = re.search(pat, text, re.IGNORECASE)
            if m:
                return m.group(1).strip()
        return "Unknown Director"

    @staticmethod
    def _extract_transaction_amounts(text: str) -> tuple[float | None, float | None]:
        """
        Extract acquired and disposed share quantities from Form 29B or 29C text.
        Supports both "Acquired: 1,000,000" and "1,000,000\nAcquired" ordering.
        """
        acq_patterns = [
            re.compile(r"(?:acquired?|bought?|purchased?|acquisition)[:\s]+([0-9,]+)", re.IGNORECASE),
            re.compile(r"([0-9,]+)[:\s]+(?:acquired?|bought?|purchased?|acquisition)", re.IGNORECASE)
        ]
        disp_patterns = [
            re.compile(r"(?:disposed?|sold?|disposal)[:\s]+([0-9,]+)", re.IGNORECASE),
            re.compile(r"([0-9,]+)[:\s]+(?:disposed?|sold?|disposal)", re.IGNORECASE)
        ]

        acquired = None
        for pat in acq_patterns:
            m = pat.search(text)
            if m:
                try:
                    acquired = float(m.group(1).replace(",", ""))
                    break
                except ValueError:
                    continue

        disposed = None
        for pat in disp_patterns:
            m = pat.search(text)
            if m:
                try:
                    disposed = float(m.group(1).replace(",", ""))
                    break
                except ValueError:
                    continue

        return acquired, disposed

    @staticmethod
    def _extract_director_transactions(text: str) -> tuple[float | None, float | None]:
        """Extract shares acquired and disposed from Form 29C."""
        return PDFExtractor._extract_transaction_amounts(text)

    # ------------------------------------------------------------------
    # Quarterly Report Parsers (Metrics 19, 20, 21)
    # ------------------------------------------------------------------

    @staticmethod
    def _extract_backlog(text: str) -> tuple[float | None, str | None]:
        """
        Extract order book / backlog value from quarterly report text.

        Returns:
            (backlog_value_myr, raw_text_snippet)
        """
        for pattern in _BACKLOG_PATTERNS:
            m = pattern.search(text)
            if m:
                raw_value_str = m.group(1).replace(",", "")
                try:
                    value = float(raw_value_str)
                    # Detect units: convert billion → million → raw MYR
                    context = m.group(0).lower()
                    if "bil" in context:
                        value *= 1_000_000_000
                    elif "mil" in context or " m " in context:
                        value *= 1_000_000
                    snippet = text[max(0, m.start() - 100):m.end() + 100].strip()
                    return value, snippet
                except ValueError:
                    continue
        return None, None

    @staticmethod
    def _extract_kpi_beat(text: str) -> tuple[bool | None, str | None]:
        """
        Determine if company beat/missed its own KPI guidance.

        Returns:
            (True = beat, False = miss, None = not mentioned), snippet
        """
        for pattern in _KPI_BEAT_PATTERNS:
            m = pattern.search(text)
            if m:
                snippet = text[max(0, m.start() - 100):m.end() + 100].strip()
                return True, snippet

        for pattern in _KPI_MISS_PATTERNS:
            m = pattern.search(text)
            if m:
                snippet = text[max(0, m.start() - 100):m.end() + 100].strip()
                return False, snippet

        return None, None
