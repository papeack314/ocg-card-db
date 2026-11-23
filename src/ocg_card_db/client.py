"""HTTP client for the official Yu-Gi-Oh! OCG card database search."""

import time
from collections.abc import Callable, Mapping
from typing import Protocol

import requests

from ocg_card_db.rate_limit import RateLimiter

BASE_URL = "https://www.db.yugioh-card.com/yugiohdb/card_search.action"
HEADERS: Mapping[str, str] = {"User-Agent": "Mozilla/5.0", "Accept-Language": "ja"}
PAGE_SIZE = 100
# Search all cards released since 1999-01-01, newest release first, 100 per page.
SEARCH_PARAMS: Mapping[str, str] = {
    "mode": "1",
    "stype": "1",
    "link_m": "2",
    "othercon": "2",
    "releaseYStart": "1999",
    "releaseMStart": "1",
    "releaseDStart": "1",
    "sort": "21",
    "rp": str(PAGE_SIZE),
    "request_locale": "ja",
}
FORM_PARAMS: Mapping[str, str] = {"wname": "CardSearch", "request_locale": "ja"}


class FetchError(Exception):
    """A page could not be fetched after all retries, or a non-retryable error occurred."""

    def __init__(self, message: str, page: int) -> None:
        super().__init__(f"ページ {page} の取得に失敗しました: {message}")
        self.page = page


class _Retryable(Exception):
    pass


class HttpResponse(Protocol):
    @property
    def status_code(self) -> int: ...

    @property
    def text(self) -> str: ...


class HttpSession(Protocol):
    def get(
        self,
        url: str,
        *,
        params: Mapping[str, str],
        headers: Mapping[str, str],
        timeout: float,
    ) -> HttpResponse: ...


def requests_session() -> HttpSession:
    """Create the default HTTP session."""
    return requests.Session()


def looks_like_result(text: str) -> bool:
    """True when the HTML is a result list or an explicit "no data" page."""
    return 'id="card_list"' in text or 'class="no_data"' in text


class OfficialDbClient:
    """Fetch search result pages while respecting the rate limit and the server session."""

    def __init__(
        self,
        rate_limiter: RateLimiter,
        session_factory: Callable[[], HttpSession] = requests_session,
        max_retries: int = 3,
        timeout: float = 30.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._limiter = rate_limiter
        self._session_factory = session_factory
        self._max_retries = max_retries
        self._timeout = timeout
        self._sleep = sleep
        self._session: HttpSession | None = None
        self._search_started = False

    def fetch_page(self, page: int) -> str:
        """Return the HTML of result page ``page`` (1-based)."""
        attempt = 0
        while True:
            try:
                return self._fetch_once(page)
            except _Retryable as exc:
                if attempt >= self._max_retries:
                    raise FetchError(
                        f"再試行の上限 ({self._max_retries} 回) に達しました: {exc}", page
                    ) from exc
                self._sleep(self._limiter.min_interval * 2**attempt)
                attempt += 1

    def _fetch_once(self, page: int) -> str:
        session = self._ensure_session(page)
        if not self._search_started or page == 1:
            text = self._get(session, {"ope": "1", "sess": "1", "page": "1", **SEARCH_PARAMS}, page)
            self._search_started = True
            if page == 1:
                return self._check_result(text)
            self._check_result(text)
        text = self._get(
            session, {"ope": "1", "sess": "2", "page": str(page), **SEARCH_PARAMS}, page
        )
        return self._check_result(text)

    def _ensure_session(self, page: int) -> HttpSession:
        if self._session is None:
            session = self._session_factory()
            # Open the search form first so the server issues its cookies.
            self._get(session, FORM_PARAMS, page)
            self._session = session
            self._search_started = False
        return self._session

    def _check_result(self, text: str) -> str:
        if not looks_like_result(text):
            self._session = None
            self._search_started = False
            raise _Retryable("検索結果ではない応答を受信しました (セッション切れの可能性)")
        return text

    def _get(self, session: HttpSession, params: Mapping[str, str], page: int) -> str:
        self._limiter.wait()
        try:
            response = session.get(
                BASE_URL, params=dict(params), headers=HEADERS, timeout=self._timeout
            )
        except (requests.Timeout, requests.ConnectionError) as exc:
            raise _Retryable(f"通信エラー: {exc}") from exc
        status = response.status_code
        if status == 429 or status >= 500:
            raise _Retryable(f"HTTP {status}")
        if status >= 400:
            raise FetchError(f"HTTP {status}", page)
        return response.text
