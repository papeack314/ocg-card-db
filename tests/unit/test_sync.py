from collections.abc import Mapping

from ocg_card_db import sync
from ocg_card_db.client import FetchError
from ocg_card_db.models import ParsedPage, SyncResult
from ocg_card_db.parser import CardParseError
from tests.unit.fakes import FakePageSource, FakeParser, InMemoryCardRepository, paged, spell

# 250 cards, newest first: cid 250 .. 1 -> pages of 100, 100, 50.
ALL = list(range(250, 0, -1))


class RecordingProgress:
    def __init__(self) -> None:
        self.events: list[tuple[int, int | None, int, int | None]] = []

    def update(
        self,
        *,
        page: int,
        total_pages: int | None,
        cards: int,
        total_cards: int | None,
        result: SyncResult,
    ) -> None:
        self.events.append((page, total_pages, cards, total_cards))


def run(
    pages: Mapping[int, ParsedPage],
    repo: InMemoryCardRepository,
    *,
    full: bool,
    max_pages: int | None = None,
) -> tuple[SyncResult, FakePageSource]:
    source = FakePageSource()
    result = sync.run(source, FakeParser(pages), repo, full=full, max_pages=max_pages)
    return result, source


# ---------- full mode (US1) ----------


def test_full_mode_imports_everything() -> None:
    repo = InMemoryCardRepository()
    result, source = run(paged(ALL), repo, full=True)
    assert result.stop_reason == "completed"
    assert result.inserted == 250
    assert source.requested == [1, 2, 3]
    assert len(repo.cards) == 250


def test_completed_on_empty_page_when_total_unknown() -> None:
    pages = {1: ParsedPage(cards=(spell(1),), total_count=None)}
    result, source = run(pages, InMemoryCardRepository(), full=True)
    assert result.stop_reason == "completed"
    assert source.requested == [1, 2]


def test_page_limit() -> None:
    result, source = run(paged(ALL), InMemoryCardRepository(), full=True, max_pages=2)
    assert result.stop_reason == "page_limit"
    assert source.requested == [1, 2]
    assert result.inserted == 200


def test_rerun_is_idempotent() -> None:
    repo = InMemoryCardRepository()
    run(paged(ALL), repo, full=True)
    result, _ = run(paged(ALL), repo, full=True)
    assert (result.inserted, result.updated, result.unchanged) == (0, 0, 250)
    assert len(repo.cards) == 250


def test_changed_content_counts_as_update() -> None:
    repo = InMemoryCardRepository()
    run(paged(ALL), repo, full=True)
    pages = paged(ALL)
    first = pages[1]
    pages[1] = ParsedPage(
        cards=(spell(250, text="エラッタ後"), *first.cards[1:]), total_count=first.total_count
    )
    result, _ = run(pages, repo, full=True)
    assert result.updated == 1
    assert repo.cards[250].text == "エラッタ後"


def test_duplicate_cid_across_pages_is_skipped() -> None:
    pages = {
        1: ParsedPage(cards=(spell(3), spell(2)), total_count=None),
        2: ParsedPage(cards=(spell(2), spell(1)), total_count=None),
    }
    result, _ = run(pages, InMemoryCardRepository(), full=True)
    assert result.skipped_duplicates == 1
    assert result.inserted == 3


def test_failed_page_is_not_committed() -> None:
    repo = InMemoryCardRepository(fail_on_cid=120)
    result, _ = run(paged(ALL), repo, full=True)
    assert result.stop_reason == "error"
    assert result.error is not None and "ページ 2" in result.error
    assert len(repo.cards) == 100  # only page 1 was committed


def test_parse_error_stops_with_error() -> None:
    def bad_parse(text: str) -> ParsedPage:
        raise CardParseError("未知の区分値です", cid=1, name="x")

    result = sync.run(FakePageSource(), bad_parse, InMemoryCardRepository(), full=True)
    assert result.stop_reason == "error"
    assert result.error is not None and "cid=1" in result.error


def test_fetch_error_stops_with_error() -> None:
    class Failing:
        def fetch_page(self, page: int) -> str:
            raise FetchError("HTTP 500", page)

    result = sync.run(Failing(), FakeParser({}), InMemoryCardRepository(), full=True)
    assert result.stop_reason == "error"


def test_keyboard_interrupt_keeps_committed_pages() -> None:
    class Interrupting(FakePageSource):
        def fetch_page(self, page: int) -> str:
            if page == 2:
                raise KeyboardInterrupt
            return super().fetch_page(page)

    repo = InMemoryCardRepository()
    result = sync.run(Interrupting(), FakeParser(paged(ALL)), repo, full=True)
    assert result.stop_reason == "interrupted"
    assert len(repo.cards) == 100


def test_progress_called_per_page() -> None:
    progress = RecordingProgress()
    sync.run(
        FakePageSource(),
        FakeParser(paged(ALL)),
        InMemoryCardRepository(),
        full=True,
        progress=progress,
    )
    assert progress.events == [(1, 3, 100, 250), (2, 3, 200, 250), (3, 3, 250, 250)]


# ---------- normal (incremental) mode (US2) ----------


def test_normal_mode_on_empty_db_imports_everything() -> None:
    result, source = run(paged(ALL), InMemoryCardRepository(), full=False)
    assert result.stop_reason == "completed"
    assert result.inserted == 250
    assert source.requested == [1, 2, 3]


def test_normal_mode_stops_on_first_page_with_existing() -> None:
    repo = InMemoryCardRepository()
    run(paged(ALL), repo, full=True)
    result, source = run(paged(ALL), repo, full=False)
    assert result.stop_reason == "reached_existing"
    assert source.requested == [1]
    assert (result.inserted, result.unchanged) == (0, 100)


def test_normal_mode_stops_on_page_where_new_cards_end() -> None:
    repo = InMemoryCardRepository()
    run(paged(ALL[130:]), repo, full=True)  # older 120 cards already stored
    result, source = run(paged(ALL), repo, full=False)
    assert result.stop_reason == "reached_existing"
    assert source.requested == [1, 2]
    assert result.inserted == 130
    assert len(repo.cards) == 250


def test_normal_mode_stores_new_cards_after_existing_on_same_page() -> None:
    repo = InMemoryCardRepository()
    run(paged(ALL), repo, full=True)
    for cid in (240, 210, 160):  # all on page 1, behind existing cards
        del repo.cards[cid]
    result, source = run(paged(ALL), repo, full=False)
    assert result.stop_reason == "reached_existing"
    assert source.requested == [1]
    assert (result.inserted, result.unchanged) == (3, 97)


def test_incremental_request_count_is_small() -> None:
    # SC-005: ~100 new cards on top of a large DB needs only a couple of pages.
    cids = list(range(14500, 0, -1))
    repo = InMemoryCardRepository()
    run(paged(cids[100:]), repo, full=True)
    _, source = run(paged(cids), repo, full=False)
    assert len(source.requested) <= 2
    assert len(source.requested) / 145 <= 0.05
