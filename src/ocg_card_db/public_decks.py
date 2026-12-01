"""Public deck recipes and the popular deck ranking from the official database.

Used as evidence of which cards are played in practice (docs/strategy/synergy-agent.md 3.3):
whether a card appears in tournament decks, and in which section. Adoption rates are not used
for ranking. Only card ids, names, counts, deck names and likes are stored; no card texts.

- The ranking (``trends_search.action?ope=1``) lists about 30 categories (themes or theme
  combinations) with their main cards, based on decks registered for official events.
- Deck search (``deck_search.action``) needs a session and its form token; results are 100 per
  page, newest first. ``deck_type=0`` is OCG (master rule) and ``deckStyle=1`` tournament decks.
"""

from __future__ import annotations

import html
import re
import sys
from collections.abc import Iterable, Mapping, Sequence, Set
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import psycopg
import requests

from ocg_card_db.client import HEADERS
from ocg_card_db.decks import Deck, parse_deck_html
from ocg_card_db.rate_limit import RateLimiter

if TYPE_CHECKING:
    from ocg_card_db.search import Card

SITE = "https://www.db.yugioh-card.com/yugiohdb"
TRENDS_URL = f"{SITE}/trends_search.action"
SEARCH_URL = f"{SITE}/deck_search.action"
DECK_URL = f"{SITE}/member_deck.action"


# ---------------------------------------------------------------- parsing


@dataclass(frozen=True, slots=True)
class TrendEntry:
    rank: int
    label: str  # 「ハーピィ + ドラグニティ + アマゾネス」
    category_ids: tuple[int, ...]
    card_cids: tuple[int, ...]  # 主な採用カード


@dataclass(frozen=True, slots=True)
class DeckRef:
    cgid: str
    dno: int


@dataclass
class PublicDeck:
    ref: DeckRef
    deck: Deck
    likes: int | None  # only shown to logged-in users; usually None
    category_label: str = ""
    category_ids: tuple[int, ...] = field(default_factory=tuple)
    categories: tuple[str, ...] = ()  # registered on the deck


_ENTRY_END = "このカテゴリーを使用しているデッキを検索"


def parse_trends(page: str) -> list[TrendEntry]:
    """The ranking entries in order (empty if the page has none)."""
    start = page.find("カテゴリー名 / 主な採用カード")
    if start < 0:
        return []
    out = []
    chunks = page[start:].split(_ENTRY_END)
    for chunk in chunks[:-1]:
        text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", chunk))
        m = re.search(r"(\d+)\s+(.+?)\s+\u2228", text)  # the toggle mark after the label
        if not m:
            continue
        cids = tuple(dict.fromkeys(int(c) for c in re.findall(r"cid=(\d+)", chunk)))
        out.append(TrendEntry(int(m.group(1)), html.unescape(m.group(2)).strip(), (), cids))
    # The category ids are in the links that follow each entry, in the same order.
    links = re.findall(r"deck_search\.action\?dckCategoryMst=([\d,]+)", page[start:])
    return [
        TrendEntry(e.rank, e.label, tuple(int(x) for x in links[i].split(",")), e.card_cids)
        if i < len(links)
        else e
        for i, e in enumerate(out)
    ]


def parse_search_results(page: str) -> list[DeckRef]:
    """Decks on a search result page, in the order shown."""
    refs = []
    for cgid, dno in re.findall(
        r"member_deck\.action\?ope=1&(?:amp;)?wname=MemberDeck[^\"]*?cgid=([0-9a-f]+)&(?:amp;)?dno=(\d+)",
        page,
    ):
        ref = DeckRef(cgid, int(dno))
        if ref not in refs:
            refs.append(ref)
    return refs


def parse_categories(page: str) -> tuple[str, ...]:
    """The deck's registered categories (「登録カテゴリー」)."""
    m = re.search(r'<dd class="regist_category">(.*?)</dd>', page, re.S)
    if not m:
        return ()
    return tuple(
        html.unescape(x).strip() for x in re.findall(r"<span[^>]*>(.*?)</span>", m.group(1))
    )


def parse_likes(page: str) -> int | None:
    m = re.search(r'id="likesCnt">\s*(\d+)', page)
    return int(m.group(1)) if m else None


def form_token(page: str) -> str | None:
    m = re.search(r'name="ytkn" value="([0-9a-f]+)"', page)
    return m.group(1) if m else None


# ---------------------------------------------------------------- fetching


class DeckSiteClient:
    """Fetches the ranking, deck searches and deck pages with a minimum interval."""

    def __init__(self, limiter: RateLimiter, timeout: float = 30.0) -> None:
        self._limiter = limiter
        self._timeout = timeout
        self._session = requests.Session()
        self._token: str | None = None

    def _get(self, url: str, params: dict[str, str]) -> str:
        self._limiter.wait()
        r = self._session.get(url, params=params, headers=dict(HEADERS), timeout=self._timeout)
        r.raise_for_status()
        return r.text

    def trends(self) -> list[TrendEntry]:
        return parse_trends(self._get(TRENDS_URL, {"ope": "1", "request_locale": "ja"}))

    def search(self, category_ids: Sequence[int], *, tournament: bool = True) -> list[DeckRef]:
        """Newest OCG decks of the categories (tournament decks only by default)."""
        if self._token is None:
            form = self._get(SEARCH_URL, {"wname": "MemberDeck", "request_locale": "ja"})
            self._token = form_token(form)
        data = [
            ("ope", "1"),
            ("wname", "MemberDeck"),
            ("ytkn", self._token or ""),
            ("sort", "1"),
            ("deck_type", "0"),
            ("dckCategoryMst", ",".join(str(c) for c in category_ids)),
        ]
        if tournament:
            data.append(("deckStyle", "1"))
        self._limiter.wait()
        r = self._session.post(
            SEARCH_URL,
            params={"request_locale": "ja"},
            data=data,
            headers=dict(HEADERS),
            timeout=self._timeout,
        )
        r.raise_for_status()
        new_token = form_token(r.text)
        if new_token:
            self._token = new_token
        return parse_search_results(r.text)

    def deck(self, ref: DeckRef) -> tuple[Deck, int | None, tuple[str, ...]]:
        page = self._get(
            DECK_URL,
            {"ope": "1", "wname": "MemberDeck", "cgid": ref.cgid, "dno": str(ref.dno),
             "request_locale": "ja"},
        )  # fmt: skip
        return parse_deck_html(page), parse_likes(page), parse_categories(page)


def collect(
    client: DeckSiteClient,
    *,
    top: int,
    per_category: int,
    exclude_owners: Iterable[str] = (),
    scan: int = 15,
    ranks: Iterable[int] = (),
) -> tuple[list[TrendEntry], list[PublicDeck]]:
    """The ranking and up to ``per_category`` newest tournament decks of its top categories.

    The search returns decks of any of the categories, so a deck is kept only when its registered
    categories include every category of the ranking entry (「A + B + C」). At most ``scan``
    decks are opened per entry.
    """
    excluded = set(exclude_owners)
    trends = client.trends()[:top]
    only = set(ranks)
    decks: list[PublicDeck] = []
    seen: set[DeckRef] = set()
    for entry in trends:
        if only and entry.rank not in only:
            continue
        refs = [r for r in client.search(entry.category_ids) if r.cgid not in excluded]
        wanted = {x.strip() for x in entry.label.split("+")}
        taken = 0
        for ref in refs[:scan]:
            if taken >= per_category:
                break
            if ref in seen:
                continue
            seen.add(ref)
            try:
                deck, likes, categories = client.deck(ref)
            except (
                requests.RequestException,
                ValueError,
            ) as exc:  # one bad page must not stop the run
                print(f"  取得できませんでした ({ref.cgid}/{ref.dno}): {exc}", file=sys.stderr)
                continue
            if not wanted <= set(categories):
                continue
            decks.append(PublicDeck(ref, deck, likes, entry.label, entry.category_ids, categories))
            taken += 1
        print(f"{entry.rank:>2} {entry.label}: {taken} 件", flush=True)
    return trends, decks


# ---------------------------------------------------------------- storage

SCHEMA = """
CREATE TABLE IF NOT EXISTS deck_trends (
    fetched_on   date NOT NULL,
    rank         smallint NOT NULL,
    label        text NOT NULL,
    category_ids integer[] NOT NULL,
    card_cids    integer[] NOT NULL,
    PRIMARY KEY (fetched_on, rank)
);
CREATE TABLE IF NOT EXISTS public_decks (
    cgid           text NOT NULL,
    dno            integer NOT NULL,
    name           text NOT NULL,
    category_label text NOT NULL,
    category_ids   integer[] NOT NULL,
    likes          integer,
    fetched_at     timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (cgid, dno)
);
ALTER TABLE public_decks ADD COLUMN IF NOT EXISTS categories text[] NOT NULL DEFAULT '{}';
CREATE TABLE IF NOT EXISTS public_deck_cards (
    cgid    text NOT NULL,
    dno     integer NOT NULL,
    section text NOT NULL CHECK (section IN ('main', 'extra', 'side')),
    cid     integer NOT NULL,
    count   smallint NOT NULL,
    PRIMARY KEY (cgid, dno, section, cid),
    FOREIGN KEY (cgid, dno) REFERENCES public_decks (cgid, dno) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS public_deck_cards_cid_idx ON public_deck_cards (cid);
"""


def save(
    conn: psycopg.Connection[tuple[object, ...]],
    trends: Sequence[TrendEntry],
    decks: Sequence[PublicDeck],
) -> None:
    conn.execute(SCHEMA)
    for e in trends:
        conn.execute(
            "INSERT INTO deck_trends (fetched_on, rank, label, category_ids, card_cids)"
            " VALUES (current_date, %s, %s, %s, %s) ON CONFLICT (fetched_on, rank) DO UPDATE"
            " SET label = excluded.label, category_ids = excluded.category_ids,"
            " card_cids = excluded.card_cids",
            (e.rank, e.label, list(e.category_ids), list(e.card_cids)),
        )
    for d in decks:
        conn.execute(
            "DELETE FROM public_decks WHERE cgid = %s AND dno = %s", (d.ref.cgid, d.ref.dno)
        )
        conn.execute(
            "INSERT INTO public_decks"
            " (cgid, dno, name, category_label, category_ids, likes, categories)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (
                d.ref.cgid,
                d.ref.dno,
                d.deck.name,
                d.category_label,
                list(d.category_ids),
                d.likes,
                list(d.categories),
            ),
        )
        for section, cards in (
            ("main", d.deck.main),
            ("extra", d.deck.extra),
            ("side", d.deck.side),
        ):
            for c in cards:
                conn.execute(
                    "INSERT INTO public_deck_cards (cgid, dno, section, cid, count)"
                    " VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
                    (d.ref.cgid, d.ref.dno, section, c.cid, c.count),
                )
    conn.commit()


@dataclass(frozen=True, slots=True)
class Adoption:
    """In how many collected decks a card appears, by section, and in which categories."""

    main: int = 0
    extra: int = 0
    side: int = 0
    by_category: tuple[tuple[str, int], ...] = ()  # (category label, decks), most decks first

    @property
    def categories(self) -> tuple[str, ...]:
        return tuple(k for k, _ in self.by_category)

    @property
    def decks(self) -> int:
        return max(self.main, self.extra, self.side)

    def summary(self) -> str:
        parts = [
            f"{n} {k}"
            for k, n in (("メイン", self.main), ("EX", self.extra), ("サイド", self.side))
            if n
        ]
        return "・".join(parts)

    def category_summary(self) -> str:
        """「レイズ・ムーン 3、ブルーアイズ 1」: decks per category label."""
        return "、".join(f"{k} {n}" for k, n in self.by_category)


def load_adoption(conn: psycopg.Connection[tuple[object, ...]]) -> dict[int, Adoption]:
    """Adoption of every card that appears in a collected deck (empty if none collected)."""
    exists = conn.execute("SELECT to_regclass('public_deck_cards') IS NOT NULL").fetchone()
    if not exists or not exists[0]:
        return {}
    rows = conn.execute(
        """
        SELECT c.cid,
               count(DISTINCT (c.cgid, c.dno)) FILTER (WHERE c.section = 'main'),
               count(DISTINCT (c.cgid, c.dno)) FILTER (WHERE c.section = 'extra'),
               count(DISTINCT (c.cgid, c.dno)) FILTER (WHERE c.section = 'side')
        FROM public_deck_cards c
        GROUP BY c.cid
        """
    ).fetchall()
    per_category: dict[int, list[tuple[str, int]]] = {}
    for cid, label, n in conn.execute(
        """
        SELECT c.cid, d.category_label, count(DISTINCT (c.cgid, c.dno))
        FROM public_deck_cards c JOIN public_decks d USING (cgid, dno)
        GROUP BY c.cid, d.category_label
        ORDER BY 3 DESC, 2
        """
    ).fetchall():
        per_category.setdefault(int(cid), []).append((str(label), int(n)))  # type: ignore[call-overload]
    return {
        int(r[0]): Adoption(  # type: ignore[call-overload]
            int(r[1]),  # type: ignore[call-overload]
            int(r[2]),  # type: ignore[call-overload]
            int(r[3]),  # type: ignore[call-overload]
            tuple(per_category.get(int(r[0]), ())),  # type: ignore[call-overload]
        )
        for r in rows
    }


# ---------------------------------------------------------------- hiding (measurement)

HIDE_ENV = "OCG_HIDE_ADOPTION"


def parse_hidden(value: str, cards: Sequence[Card]) -> tuple[set[int], list[str]]:
    """Resolve card names separated by newlines, commas or 「、」 to cids.

    Names are matched like ``cards show`` (spaces and width ignored). Returns the cids and the
    names that matched no card.
    """
    from ocg_card_db.search import find_by_name

    cids: set[int] = set()
    unknown: list[str] = []
    for name in re.split(r"[\n,、]", value):
        name = name.strip()
        if not name:
            continue
        card, _ = find_by_name(cards, name)
        if card is None:
            unknown.append(name)
        else:
            cids.add(card.cid)
    return cids, unknown


def hide_adoption(adoption: Mapping[int, Adoption], hidden: Set[int]) -> dict[int, Adoption]:
    """Adoption without the hidden cards: they look like cards with no collected deck."""
    return {cid: a for cid, a in adoption.items() if cid not in hidden}


def hide_trends(
    trends: Sequence[tuple[int, str, list[int]]], hidden: Set[int]
) -> list[tuple[int, str, list[int]]]:
    """The ranking without the hidden cards among the main cards of each entry."""
    return [(rank, label, [c for c in cids if c not in hidden]) for rank, label, cids in trends]


# ---------------------------------------------------------------- co-occurrence

SECTIONS = ("main", "extra", "side")


@dataclass(frozen=True, slots=True)
class DeckCards:
    """The cards of one collected deck, by section."""

    category_label: str
    sections: Mapping[str, frozenset[int]]

    def all_cards(self) -> frozenset[int]:
        return frozenset().union(*self.sections.values())


@dataclass(frozen=True, slots=True)
class CooccurRow:
    cid: int
    decks: int  # decks with the target that also hold this card
    by_category: tuple[tuple[str, int], ...]  # (category label, decks), most decks first


@dataclass(frozen=True, slots=True)
class Cooccurrence:
    target: int
    decks: int  # decks holding the target (in the given section)
    rows: tuple[CooccurRow, ...]


def load_deck_cards(conn: psycopg.Connection[tuple[object, ...]]) -> dict[DeckRef, DeckCards]:
    """The cards of every collected deck (empty if none collected)."""
    exists = conn.execute("SELECT to_regclass('public_deck_cards') IS NOT NULL").fetchone()
    if not exists or not exists[0]:
        return {}
    labels = {
        DeckRef(str(r[0]), int(r[1])): str(r[2])  # type: ignore[call-overload]
        for r in conn.execute("SELECT cgid, dno, category_label FROM public_decks").fetchall()
    }
    parts: dict[DeckRef, dict[str, set[int]]] = {}
    for cgid, dno, section, cid in conn.execute(
        "SELECT cgid, dno, section, cid FROM public_deck_cards"
    ).fetchall():
        ref = DeckRef(str(cgid), int(dno))  # type: ignore[call-overload]
        parts.setdefault(ref, {s: set() for s in SECTIONS})[str(section)].add(int(cid))  # type: ignore[call-overload]
    return {
        ref: DeckCards(labels.get(ref, ""), {s: frozenset(c) for s, c in secs.items()})
        for ref, secs in parts.items()
    }


def cooccurrence(
    decks: Mapping[DeckRef, DeckCards],
    target: int,
    section: str | None = None,
    hidden: Set[int] = frozenset(),
) -> Cooccurrence:
    """Cards found in the same collected decks as ``target``.

    A deck counts when it holds the target (in ``section`` if given); its other cards count in
    any section. Hidden cards are neither a target nor a result. Most decks first, then newest
    (higher cid) first. A count of decks, not an adoption rate.
    """
    if target in hidden:
        return Cooccurrence(target, 0, ())
    with_target = [
        d
        for d in decks.values()
        if target in (d.sections.get(section, frozenset()) if section else d.all_cards())
    ]
    per_card: dict[int, dict[str, int]] = {}
    for d in with_target:
        for cid in d.all_cards() - {target} - hidden:
            cats = per_card.setdefault(cid, {})
            cats[d.category_label] = cats.get(d.category_label, 0) + 1
    rows = [
        CooccurRow(
            cid,
            sum(cats.values()),
            tuple(sorted(cats.items(), key=lambda kv: (-kv[1], kv[0]))),
        )
        for cid, cats in per_card.items()
    ]
    rows.sort(key=lambda r: (-r.decks, -r.cid))
    return Cooccurrence(target, len(with_target), tuple(rows))
