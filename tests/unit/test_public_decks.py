"""Parsing of the deck ranking, deck search results and deck pages (fictional fragments)."""

from ocg_card_db.decks import Deck, DeckCard
from ocg_card_db.public_decks import (
    DeckRef,
    TrendEntry,
    collect,
    form_token,
    parse_categories,
    parse_likes,
    parse_search_results,
    parse_trends,
)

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
