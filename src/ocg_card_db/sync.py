"""Fetch loop: walk result pages newest-first and store them, stopping when appropriate."""

import math
from collections.abc import Callable
from typing import Protocol

from ocg_card_db.client import PAGE_SIZE, FetchError
from ocg_card_db.models import ParsedCard, ParsedPage, SyncResult
from ocg_card_db.parser import CardParseError, SessionExpiredError
from ocg_card_db.repository import CardRepository, RepositoryError


class PageSource(Protocol):
    def fetch_page(self, page: int) -> str: ...


class ProgressReporter(Protocol):
    def update(
        self,
        *,
        page: int,
        total_pages: int | None,
        cards: int,
        total_cards: int | None,
        result: SyncResult,
    ) -> None: ...


class NullProgress:
    def update(
        self,
        *,
        page: int,
        total_pages: int | None,
        cards: int,
        total_cards: int | None,
        result: SyncResult,
    ) -> None:
        pass


def run(
    source: PageSource,
    parse: Callable[[str], ParsedPage],
    repo: CardRepository,
    *,
    full: bool,
    max_pages: int | None = None,
    progress: ProgressReporter | None = None,
) -> SyncResult:
    """Fetch pages starting from the newest and upsert them, one transaction per page.

    In normal mode the run stops after the first page that contains an already stored
    card. In full mode every page is processed.
    """
    reporter = progress or NullProgress()
    result = SyncResult()
    seen: set[int] = set()
    total_cards: int | None = None
    total_pages: int | None = None
    processed = 0
    page = 1
    try:
        while True:
            if max_pages is not None and page > max_pages:
                result.stop_reason = "page_limit"
                break
            parsed = parse(source.fetch_page(page))
            result.pages_fetched += 1
            if total_cards is None and parsed.total_count is not None:
                total_cards = parsed.total_count
                total_pages = math.ceil(total_cards / PAGE_SIZE)
            if not parsed.cards:
                result.stop_reason = "completed"
                break

            unique: list[ParsedCard] = []
            for card in parsed.cards:
                if card.cid in seen:
                    result.skipped_duplicates += 1
                else:
                    seen.add(card.cid)
                    unique.append(card)

            existing = set() if full else repo.existing_cids(c.cid for c in unique)
            counts = repo.upsert_page(unique)
            result.inserted += counts.inserted
            result.updated += counts.updated
            result.unchanged += counts.unchanged
            processed += len(parsed.cards)
            reporter.update(
                page=page,
                total_pages=total_pages,
                cards=processed,
                total_cards=total_cards,
                result=result,
            )

            if existing:
                result.stop_reason = "reached_existing"
                break
            if total_pages is not None and page >= total_pages:
                result.stop_reason = "completed"
                break
            page += 1
    except (FetchError, CardParseError, SessionExpiredError, RepositoryError) as exc:
        result.stop_reason = "error"
        result.error = f"ページ {page}: {exc}"
    except KeyboardInterrupt:
        result.stop_reason = "interrupted"
    return result
