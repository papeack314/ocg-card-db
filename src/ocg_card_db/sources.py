"""Reverse lookup: which effects can bring a given card to the hand, field, graveyard ...

For combo routes (.claude/skills/synergy, question type E): before concluding that a card is only
reachable by luck, list every effect whose text can search, set, send, special summon, equip or
banish it. The text is read with a few patterns, not an effect IR:

- a noun phrase ending in モンスター / カード / 魔法 / 罠 ... whose modifiers (theme names in 「」,
  attribute, type, level / rank / link, ATK / DEF, monster kinds, 「〜以外」) all hold for the card;
- or the card's own name in 「」 (also its rule name 「X」として扱う);

followed in the same sentence (or the next one, after 「対象として」) by a verb such as
手札に加える, セットする, 墓地へ送る, 特殊召喚, 装備, 除外. A phrase with no modifier at all
(「モンスター１体」「カード」) is skipped: it would match every card. Phrases about the opponent's
cards or about the card itself (「このカード」) are skipped. Results are candidates to read with
``cards show``.
"""

from __future__ import annotations

import argparse
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from ocg_card_db.public_decks import Adoption
from ocg_card_db.search import Card, find_by_name, rule_names, split_effects

RACES = [
    "ドラゴン族",
    "アンデット族",
    "悪魔族",
    "炎族",
    "海竜族",
    "岩石族",
    "機械族",
    "魚族",
    "恐竜族",
    "昆虫族",
    "獣族",
    "獣戦士族",
    "植物族",
    "水族",
    "戦士族",
    "鳥獣族",
    "天使族",
    "魔法使い族",
    "雷族",
    "爬虫類族",
    "サイキック族",
    "幻神獣族",
    "創造神族",
    "幻竜族",
    "サイバース族",
    "幻想魔族",
]
ATTRIBUTES = ["光属性", "闇属性", "水属性", "炎属性", "地属性", "風属性", "神属性"]

# Verb in the text → label shown. Order matters only for the label of the first verb found.
VERBS = (
    ("手札に加え", "手札に加える"),
    ("セットする", "セット"),
    ("墓地へ送", "墓地へ送る"),
    ("特殊召喚", "特殊召喚"),
    ("装備", "装備"),
    ("除外", "除外"),
)
# Active forms only: 「墓地へ送られた」「特殊召喚した場合」 are conditions, not actions.
_VERB = re.compile(
    r"手札に加え(?=る|て|、)|セット(?=する|し(?!た)|でき(?!な))|墓地へ送(?=る|り|って)"
    r"|(?:特殊|儀式|融合)召喚(?=する|し(?!た)|でき(?!な))"
    r"|装備(?=する|し(?!た|て[いお])|魔法カード扱い|カード扱い)"
    r"|除外(?=する|し(?!た)|でき(?!な))"
)

_ZONE = re.compile(r"EXデッキ|デッキ|墓地|手札|除外状態|フィールド")


def _alt(words: Iterable[str]) -> str:
    """Alternation with the longest words first (獣戦士族 before 獣族)."""
    return "|".join(sorted(map(re.escape, words), key=len, reverse=True))


_RACE = re.compile(_alt(RACES))
_ATTR = re.compile(_alt(ATTRIBUTES))
_STAT = re.compile(r"(レベル|ランク|リンク|攻撃力|守備力)(\d+)(以下|以上)?")
_KIND_WORDS = {
    "儀式": "儀式",
    "融合": "融合",
    "シンクロ": "シンクロ",
    "S": "シンクロ",
    "エクシーズ": "エクシーズ",
    "X": "エクシーズ",
    "リンク": "リンク",
    "L": "リンク",
    "ペンデュラム": "ペンデュラム",
    "P": "ペンデュラム",
    "チューナー": "チューナー",
    "通常": "通常",
    "効果": "効果",
}
_KIND = re.compile(rf"({_alt(_KIND_WORDS)})(?=モンスター|$)")
_HEAD = re.compile(
    r"魔法・罠カード|魔法・罠|モンスターカード|モンスター"
    r"|(?:通常|速攻|永続|装備|フィールド|儀式)魔法(?:カード)?"
    r"|(?:通常|永続|カウンター)罠(?:カード)?|魔法カード|罠カード|カード"
)
_BOUNDARY = re.compile(r"[、。:●()]|から|を|として|に")
_QUOTE = re.compile(r"「([^」]+)」")
_NAME_FOLLOW = re.compile(r"(?:\d+(?:体|枚)|を|か|または|まで)")


@dataclass(frozen=True, slots=True)
class Source:
    card: Card
    label: str  # ①② ... or ""
    sentence: str  # the original sentence (with the next one when the verb is there)
    verb: str
    zone: str | None  # where it comes from, as written before the phrase (デッキ / 墓地 ...)
    score: int  # SCORE_NAME ... SCORE_KIND


def _norm(text: str) -> str:
    return unicodedata.normalize("NFKC", text)


def _in_theme(card: Card, theme: str) -> bool:
    """A card is in theme X if X is in its name or reading, or it is also treated as an X card."""
    if theme in card.name or (card.ruby and theme in card.ruby):
        return True
    rn = rule_names(card)
    return bool(rn and theme in rn.names)


def _has_name(card: Card, name: str) -> bool:
    if card.name == name:
        return True
    rn = rule_names(card)
    return bool(rn and not rn.also and name in rn.names)


def _head_ok(head: str, card: Card) -> bool:
    if head.startswith("モンスター"):
        return card.card_type == "モンスター"
    if head.startswith("魔法・罠"):
        return card.card_type in ("魔法", "罠")
    if head == "カード":
        return True
    is_spell = "魔法" in head
    if card.card_type != ("魔法" if is_spell else "罠"):
        return False
    sub = head.split("魔法" if is_spell else "罠", 1)[0]
    return not sub or card.spell_trap_type == sub


def _stat(card: Card, key: str) -> int | None:
    return {
        "レベル": card.level,
        "ランク": card.rank,
        "リンク": card.link,
        "攻撃力": card.atk,
        "守備力": card.def_,
    }[key]


def _group(text: str, quotes: Sequence[str], card: Card, *, negated: bool) -> tuple[int, bool]:
    """(number of qualifiers, whether all of them hold) for one group of modifiers."""
    checks: list[bool] = []
    # 「「X」のカード名が記された」: the card's text mentions X (not a member of theme X).
    for m in re.finditer(r"«(\d+)»の(?:カード)?名が記された", text):
        checks.append(f"「{quotes[int(m.group(1))]}」" in card.full_text())
    text = re.sub(r"«\d+»の(?:カード)?名が記された", "", text)
    for m in re.finditer(r"«(\d+)»", text):
        q = quotes[int(m.group(1))]
        # 「X」以外: not that card. Otherwise 「X」 qualifies a theme (a card named X is in it).
        checks.append(
            _has_name(card, q) or _in_theme(card, q) if not negated else _has_name(card, q)
        )
    attrs = _ATTR.findall(text)
    if attrs:
        checks.append(card.attribute in attrs)
    races = _RACE.findall(text)
    if races:
        checks.append(card.race in races)
    for key, num, cmp in _STAT.findall(text):
        value = _stat(card, key)
        n = int(num)
        checks.append(
            value is not None
            and (value <= n if cmp == "以下" else value >= n if cmp == "以上" else value == n)
        )
    for kind in _KIND.findall(text):
        checks.append(_KIND_WORDS[kind] in card.monster_types)
    return len(checks), all(checks)


GENERIC_HEADS = frozenset(
    {
        "モンスター",
        "モンスターカード",
        "カード",
        "魔法・罠",
        "魔法・罠カード",
        "魔法カード",
        "罠カード",
    }
)
# Specificity of a match, for ordering: the card's name, a theme, properties, a spell / trap kind.
SCORE_NAME, SCORE_THEME, SCORE_PROPERTY, SCORE_KIND = 3, 2, 1, 0
SCORE_HEADINGS = {
    SCORE_NAME: "カード名で指定",
    SCORE_THEME: "テーマ (「X」) で指定",
    SCORE_PROPERTY: "性質 (属性・種族・数値・種類) で指定",
    SCORE_KIND: "魔法・罠の種類だけで指定",
}


def _phrase_score(segment: str, head: str, quotes: Sequence[str], card: Card) -> int | None:
    """How specifically the phrase picks the card (None: it does not, or picks every card)."""
    if "このカード" in segment or "相手" in segment or not _head_ok(head, card):
        return None
    groups = re.split(r"以外の?", segment)
    for neg in groups[:-1]:
        n, ok = _group(neg, quotes, card, negated=True)
        if n and ok:  # the card is one of the excluded ones
            return None
    n, ok = _group(groups[-1], quotes, card, negated=False)
    if not ok:
        return None
    if n:
        return SCORE_THEME if "«" in groups[-1] else SCORE_PROPERTY
    return None if head in GENERIC_HEADS else SCORE_KIND


def _verb_after(sentences: Sequence[str], i: int, start: int) -> tuple[str, int] | None:
    """The first verb after ``start`` in sentence i, or in the next one after 「対象として」."""
    m = _VERB.search(sentences[i], start)
    if m:
        # 「…を対象として発動できる。このカードを手札から特殊召喚し」: the verb moves this card.
        return None if "このカード" in sentences[i][start : m.start()] else (m.group(0), i)
    if "対象として" in sentences[i] and i + 1 < len(sentences):
        m = _VERB.search(sentences[i + 1])
        if m and "このカード" not in sentences[i + 1][: m.start()]:
            return m.group(0), i + 1
    return None


def _stash_quotes(sentence: str) -> tuple[str, list[str]]:
    """Replace each 「…」 with «i», so words inside card names are not read as phrases."""
    quotes: list[str] = []

    def stash(m: re.Match[str]) -> str:
        quotes.append(m.group(1))
        return f"«{len(quotes) - 1}»"

    return _QUOTE.sub(stash, sentence), quotes


def _label(verb: str) -> str:
    if verb.endswith("召喚"):
        return "特殊召喚" if verb == "特殊召喚" else f"特殊召喚 ({verb})"
    return next(label for v, label in VERBS if v.startswith(verb[:2]))


def find_sources(cards: Sequence[Card], target: Card) -> list[Source]:
    out: list[Source] = []
    for card in cards:
        for effect in split_effects(card.full_text()):
            originals = [s for s in re.split(r"(?<=。)", effect.text) if s.strip()]
            normalized = [_norm(s) for s in originals]
            for i in range(len(originals)):
                sentence, quotes = _stash_quotes(normalized[i])
                found = _match_sentence(sentence, quotes, target)
                if found is None:
                    continue
                pos, score = found
                # Only the verb is looked up in the next sentence, so its quotes may stay.
                verb = _verb_after([*normalized[:i], sentence, *normalized[i + 1 :]], i, pos)
                if verb is None:
                    continue
                text = "".join(originals[i : verb[1] + 1]).strip()
                zones = _ZONE.findall(sentence[:pos])
                zone = zones[-1] if zones else None
                out.append(Source(card, effect.label, text, _label(verb[0]), zone, score))
                break  # one line per effect is enough
    return out


_OPPONENT = re.compile(r"相手(?:は|が|の(?:手札|デッキ|墓地|フィールド|EXデッキ))")


def _match_sentence(sentence: str, quotes: Sequence[str], target: Card) -> tuple[int, int] | None:
    """(end position, score) of the most specific phrase in the sentence that picks the target."""
    best: tuple[int, int] | None = None
    for m in re.finditer(r"«(\d+)»", sentence):
        q = quotes[int(m.group(1))]
        if (
            _has_name(target, q)
            and _NAME_FOLLOW.match(sentence, m.end())
            and not _OPPONENT.search(sentence, 0, m.start())
        ):
            return m.end(), SCORE_NAME
    for m in _HEAD.finditer(sentence):
        # 「〜以外」「〜扱いで」「〜を除く」「〜のカード名が記された」 do not name what is moved.
        if sentence.startswith(("以外", "扱い", "を除く", "名"), m.end()):
            continue
        if _OPPONENT.search(sentence, 0, m.start()):
            continue
        starts = [b.end() for b in _BOUNDARY.finditer(sentence, 0, m.start())]
        segment = _extend_over_exclusion(sentence, starts, m.start())
        score = _phrase_score(segment, m.group(0), quotes, target)
        if score is not None and (best is None or score > best[1]):
            best = (m.end(), score)
    return best


def _extend_over_exclusion(sentence: str, starts: Sequence[int], end: int) -> str:
    """The modifier segment before a head; a boundary inside 「…以外の」 does not cut it."""
    begin = starts[-1] if starts else 0
    k = len(starts) - 1
    # e.g. 「Lモンスター以外の自分の墓地の「X」モンスター」: no boundary inside, nothing to do.
    # 「「X」以外の「Y」モンスター」 is also one segment. A boundary just before 以外 is rare.
    while k > 0 and sentence[starts[k - 1] : begin].rstrip().endswith("以外の"):
        k -= 1
        begin = starts[k]
    return sentence[begin:end]


def run_sources(
    args: argparse.Namespace,
    cards: Sequence[Card],
    adoption: Mapping[int, Adoption] | None = None,
) -> int:
    from ocg_card_db.search import _adoption_mark

    target, close = find_by_name(cards, args.name)
    if target is None:
        hint = f" (候補: {'、'.join(close)})" if close else ""
        print(f"見つかりません: {args.name}{hint}")
        return 2
    # Most specific first (the card's name, then a theme ...); newest first within a score.
    hits = sorted(find_sources(cards, target), key=lambda h: -h.score)
    verbs = set(getattr(args, "verb", []) or [])
    if verbs:
        hits = [h for h in hits if any(v in h.verb for v in verbs)]
    if getattr(args, "theme", None):
        hits = [h for h in hits if _in_theme(h.card, args.theme)]
    limit = int(getattr(args, "limit", 50))
    print(f"《{target.name}》({target.summary()}) を手札・場・墓地などへ動かせる効果の候補")
    print(f"{len(hits)} 件 (新しい順に {min(len(hits), limit)} 件を表示)")
    heading = None
    for h in hits[:limit]:
        if SCORE_HEADINGS[h.score] != heading:
            heading = SCORE_HEADINGS[h.score]
            print(f"## {heading}")
        zone = f"{h.zone}→" if h.zone else ""
        print(f"- {h.card.name} {h.label} [{zone}{h.verb}]{_adoption_mark(h.card, adoption)}")
        print(f"    {h.sentence}")
    return 0
