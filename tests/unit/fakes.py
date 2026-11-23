"""Test doubles for the fetch pipeline."""

from collections.abc import Iterable, Mapping, Sequence

from ocg_card_db.models import ParsedCard, ParsedPage, content_hash
from ocg_card_db.repository import RepositoryError, UpsertCounts


class InMemoryCardRepository:
    """CardRepository storing content hashes in a dict, with page-level atomicity."""

    def __init__(self, fail_on_cid: int | None = None) -> None:
        self.cards: dict[int, ParsedCard] = {}
        self.fail_on_cid = fail_on_cid
        self.schema_applied = False

    def apply_schema(self) -> None:
        self.schema_applied = True

    def existing_cids(self, cids: Iterable[int]) -> set[int]:
        return {cid for cid in cids if cid in self.cards}

    def upsert_page(self, cards: Sequence[ParsedCard]) -> UpsertCounts:
        staged = dict(self.cards)
        inserted = updated = unchanged = 0
        for card in cards:
            if card.cid == self.fail_on_cid:
                raise RepositoryError(f"forced failure on {card.cid}")
            old = staged.get(card.cid)
            if old is None:
                inserted += 1
            elif content_hash(old) == content_hash(card):
                unchanged += 1
                continue
            else:
                updated += 1
            staged[card.cid] = card
        self.cards = staged
        return UpsertCounts(inserted=inserted, updated=updated, unchanged=unchanged)


class FakePageSource:
    """PageSource returning page numbers as text; pair with ``FakeParser``."""

    def __init__(self) -> None:
        self.requested: list[int] = []

    def fetch_page(self, page: int) -> str:
        self.requested.append(page)
        return str(page)


class FakeParser:
    """Maps the page number text from FakePageSource to a prepared ParsedPage."""

    def __init__(self, pages: Mapping[int, ParsedPage]) -> None:
        self.pages = pages

    def __call__(self, text: str) -> ParsedPage:
        return self.pages.get(int(text), ParsedPage(cards=(), total_count=None))


def spell(cid: int, text: str = "効果") -> ParsedCard:
    return ParsedCard(
        cid=cid,
        name=f"カード{cid}",
        ruby=None,
        card_type="魔法",
        text=text,
        spell_trap_effect="通常",
        monster=None,
    )


def paged(cids: Sequence[int], page_size: int = 100) -> dict[int, ParsedPage]:
    """Split cids (newest first) into ParsedPages carrying the total count."""
    total = len(cids)
    return {
        i // page_size + 1: ParsedPage(
            cards=tuple(spell(c) for c in cids[i : i + page_size]), total_count=total
        )
        for i in range(0, total, page_size)
    }
