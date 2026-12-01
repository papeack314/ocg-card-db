"""Parsing of the deck ranking, deck search results and deck pages (fictional fragments)."""

from collections.abc import Set

from ocg_card_db.decks import Deck, DeckCard
from ocg_card_db.public_decks import (
    Adoption,
    DeckCards,
    DeckRef,
    TrendEntry,
    collect,
    cooccurrence,
    form_token,
    hide_adoption,
    hide_trends,
    parse_categories,
    parse_hidden,
    parse_likes,
    parse_search_results,
    parse_trends,
)
from ocg_card_db.search import Card

MARK = chr(0x2228)  # the toggle mark after each label on the ranking page
CARD = '<a href="/yugiohdb/card_search.action?ope=2&cid={}">x</a>'
LINK = (
    '<a href="/yugiohdb/deck_search.action?dckCategoryMst={}">'
    "このカテゴリーを使用しているデッキを検索</a>"
)
TRENDS = (
    "<div>カテゴリー名 / 主な採用カード</div>"
    f"<div><span>1</span><span>架空</span><span>{MARK}</span>"
    + CARD.format(11)
    + CARD.format(12)
    + LINK.format("7")
    + "</div>"
    f"<div><span>2</span><span>架空 + 幻影</span><span>{MARK}</span>"
    + CARD.format(21)
    + LINK.format("7,9")
    + "</div>"
)
DECK = (
    "/yugiohdb/member_deck.action?ope=1{amp}wname=MemberDeck{amp}ytkn=x"
    "{amp}cgid={cgid}{amp}dno={dno}"
)


def test_parse_trends() -> None:
    entries = parse_trends(TRENDS)
    assert entries == [
        TrendEntry(1, "架空", (7,), (11, 12)),
        TrendEntry(2, "架空 + 幻影", (7, 9), (21,)),
    ]
    assert parse_trends("<html></html>") == []


def test_parse_search_results_and_token() -> None:
    page = '<input type="hidden" id="ytkn" name="ytkn" value="abc123">' + "".join(
        f'<a href="{DECK.format(amp=amp, cgid=cgid, dno=dno)}">'
        for amp, cgid, dno in (("&", "aa11", 3), ("&amp;", "bb22", 10), ("&", "aa11", 3))
    )
    assert parse_search_results(page) == [DeckRef("aa11", 3), DeckRef("bb22", 10)]
    assert form_token(page) == "abc123"


def test_parse_deck_page_fields() -> None:
    page = """
    <dd class="regist_category"><span >架空</span><span >M&forall;LICE</span></dd>
    <span class="num" id="likesCnt">12</span>
    """
    assert parse_categories(page) == ("架空", "M∀LICE")
    assert parse_likes(page) == 12
    assert parse_categories("") == ()
    assert parse_likes("") is None


class FakeClient:
    def __init__(self) -> None:
        self.opened: list[DeckRef] = []

    def trends(self) -> list[TrendEntry]:
        return [TrendEntry(1, "架空 + 幻影", (7, 9), (11,))]

    def search(self, category_ids: object, *, tournament: bool = True) -> list[DeckRef]:
        return [DeckRef("me", 1), DeckRef("a", 1), DeckRef("b", 2), DeckRef("c", 3)]

    def deck(self, ref: DeckRef) -> tuple[Deck, int | None, tuple[str, ...]]:
        self.opened.append(ref)
        cats = ("架空",) if ref.cgid == "a" else ("架空", "幻影")  # deck a lacks 幻影
        return Deck(f"deck {ref.cgid}", [DeckCard(11, "札", 3)]), None, cats


def test_collect_keeps_decks_of_the_whole_combination() -> None:
    client = FakeClient()
    trends, decks = collect(client, top=1, per_category=1, exclude_owners=["me"])  # type: ignore[arg-type]
    assert [d.ref for d in decks] == [DeckRef("b", 2)]
    assert DeckRef("me", 1) not in client.opened  # excluded owner is not opened
    assert decks[0].categories == ("架空", "幻影")
    assert trends[0].label == "架空 + 幻影"


# ---------------------------------------------------------------- hiding (FR-051)


def _card(cid: int, name: str) -> Card:
    return Card(cid, name, card_type="魔法", text="", spell_trap_type="通常")


HIDE_CARDS = [
    _card(1, "架空の蘇生"),
    _card(2, "マジックカード「架空の蘇生」"),
    _card(3, "架空の壺"),
]


def test_parse_hidden_splits_and_resolves_names() -> None:
    cids, unknown = parse_hidden(
        "架空の 蘇生\nマジックカード「架空の蘇生」,存在しない、", HIDE_CARDS
    )
    assert cids == {1, 2}
    assert unknown == ["存在しない"]
    assert parse_hidden("", HIDE_CARDS) == (set(), [])


def test_hide_removes_adoption_and_trend_cards() -> None:
    adoption = {1: Adoption(main=3), 3: Adoption(main=1)}
    assert hide_adoption(adoption, {1}) == {3: Adoption(main=1)}
    trends = [(1, "架空", [1, 3]), (2, "幻影", [1])]
    assert hide_trends(trends, {1}) == [(1, "架空", [3]), (2, "幻影", [])]


# ---------------------------------------------------------------- co-occurrence (FR-052)


def _deck(
    label: str, main: Set[int], extra: Set[int] = frozenset(), side: Set[int] = frozenset()
) -> DeckCards:
    return DeckCards(
        label, {"main": frozenset(main), "extra": frozenset(extra), "side": frozenset(side)}
    )


DECKS = {
    DeckRef("a", 1): _deck("架空", {10, 11, 12}),
    DeckRef("a", 2): _deck("架空", {10, 11}, extra={20}),
    DeckRef("b", 1): _deck("幻影", {11, 13}, side={10}),
    DeckRef("c", 1): _deck("幻影", {12, 13}),
}


def test_cooccurrence_counts_decks_with_the_target() -> None:
    co = cooccurrence(DECKS, 10)
    assert co.decks == 3
    assert [(r.cid, r.decks) for r in co.rows] == [(11, 3), (20, 1), (13, 1), (12, 1)]
    assert co.rows[0].by_category == (("架空", 2), ("幻影", 1))


def test_cooccurrence_section_and_hidden() -> None:
    co = cooccurrence(DECKS, 10, section="main", hidden={11})
    assert co.decks == 2
    assert [(r.cid, r.decks) for r in co.rows] == [(20, 1), (12, 1)]
    assert cooccurrence(DECKS, 10, hidden={10}).decks == 0
    assert cooccurrence(DECKS, 99).rows == ()
