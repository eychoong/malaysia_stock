"""
BaseExtractor — shared foundation for all HTTP-based scrapers.

Provides:
    - requests.Session with persistent headers
    - User-agent rotation (fake-useragent)
    - Configurable random delays between requests
    - Tenacity retry with exponential back-off on network errors
    - Structured logging
"""
from __future__ import annotations

import random
import time
from typing import Any

import requests
from fake_useragent import UserAgent
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from malaysia_stock import config
from malaysia_stock.utils.logging import get_logger

logger = get_logger(__name__)

# Shared UA rotator — created once at module level (thread-safe read)
_ua = UserAgent(browsers=["chrome", "firefox", "safari"])


class BaseExtractor:
    """
    Base class for all web scrapers in this pipeline.

    Subclasses should implement:
        fetch(symbol: str, **kwargs) -> dict
    """

    # Override in subclass to set a meaningful name for logging
    SOURCE_NAME: str = "base"

    def __init__(self) -> None:
        self._session = self._build_session()
        self._delay_min = config.SCRAPE_DELAY_MIN
        self._delay_max = config.SCRAPE_DELAY_MAX
        self.logger = get_logger(f"{__name__}.{self.SOURCE_NAME}")

    # ------------------------------------------------------------------
    # Session setup
    # ------------------------------------------------------------------

    def _build_session(self) -> requests.Session:
        session = requests.Session()
        session.headers.update(self._default_headers())
        return session

    def _default_headers(self) -> dict[str, str]:
        return {
            "User-Agent": _ua.random,
            "Accept": (
                "text/html,application/xhtml+xml,application/xml;q=0.9,"
                "image/avif,image/webp,*/*;q=0.8"
            ),
            "Accept-Language": "en-US,en;q=0.9",
            "Accept-Encoding": "gzip, deflate, br",
            "Connection": "keep-alive",
            "Upgrade-Insecure-Requests": "1",
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
        }

    def _rotate_user_agent(self) -> None:
        """Rotate user-agent before sensitive requests."""
        self._session.headers["User-Agent"] = _ua.random

    # ------------------------------------------------------------------
    # Request helpers
    # ------------------------------------------------------------------

    def _sleep(self) -> None:
        """Random delay between SCRAPE_DELAY_MIN and SCRAPE_DELAY_MAX seconds."""
        delay = random.uniform(self._delay_min, self._delay_max)
        self.logger.debug("rate_limit_sleep", seconds=round(delay, 2))
        time.sleep(delay)

    @retry(
        retry=retry_if_exception_type((requests.ConnectionError, requests.Timeout)),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=2, min=2, max=30),
        reraise=True,
    )
    def get(self, url: str, **kwargs: Any) -> requests.Response:
        """
        HTTP GET with auto-retry on transient network failures.
        Rotates user-agent and sleeps before every request.
        """
        self._rotate_user_agent()
        self._sleep()
        self.logger.info("http_get", url=url)
        resp = self._session.get(url, timeout=30, **kwargs)
        resp.raise_for_status()
        return resp

    @retry(
        retry=retry_if_exception_type((requests.ConnectionError, requests.Timeout)),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=2, min=2, max=30),
        reraise=True,
    )
    def get_json(self, url: str, **kwargs: Any) -> Any:
        """HTTP GET expecting a JSON response."""
        resp = self.get(url, **kwargs)
        return resp.json()

    # ------------------------------------------------------------------
    # Interface
    # ------------------------------------------------------------------

    def fetch(self, symbol: str, **kwargs: Any) -> dict:
        """
        Override in subclasses to return a dict of extracted metrics.
        Return an empty dict on non-fatal failure (caller handles None-safety).
        """
        raise NotImplementedError(f"{self.__class__.__name__}.fetch() not implemented")

    def close(self) -> None:
        self._session.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
