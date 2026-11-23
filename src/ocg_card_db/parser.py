"""Parse official card search result HTML into ParsedPage objects."""

import html
import re
from typing import cast

from bs4 import BeautifulSoup, Tag

from ocg_card_db import masters
from ocg_card_db.models import CardType, ParsedCard, ParsedMonster, ParsedPage

_TOTAL_RE = re.compile(r"検索結果\s*([\d,]+)\s*件")
_INT_RE = re.compile(r"-?\d+")
_LINK_IMAGE_RE = re.compile(r"link_pc/link(\d+)\.png")
_SPELL_TRAP = ("魔法", "罠")


class SessionExpiredError(Exception):
    """The response is neither a result list nor an empty result (session likely expired)."""


class CardParseError(Exception):
    """A card row could not be parsed or contained unknown master values."""

    def __init__(self, message: str, cid: int | None = None, name: str | None = None) -> None:
        super().__init__(f"{message} (cid={cid}, name={name})")
        self.cid = cid
        self.name = name


def clean_text(raw: str) -> str:
    """Turn the official (double-escaped) card text into plain text with newlines."""
    text = html.unescape(raw)
    text = re.sub(r"<br\s*/?>", "\n", text)
    text = re.sub(r"<hr\s*/?>", "", text)
    return text.strip()


def _text(tag: Tag | None) -> str | None:
    if tag is None:
        return None
    value = tag.get_text(strip=True)
    return value or None


def _require(row: Tag, selector: str) -> Tag:
    tag = row.select_one(selector)
    if tag is None:
        raise ValueError(f"必須要素が見つかりません: {selector}")
    return tag


def _int(value: str | None) -> int | None:
    match = _INT_RE.search(value or "")
    return int(match.group()) if match else None


def _stat(tag: Tag | None, label: str) -> str | None:
    """Return the raw stat notation, e.g. '2800', '?' or '-', with the label removed."""
    value = _text(tag)
    if value is None:
        return None
    return value.removeprefix(label).strip() or None


def _cid(row: Tag) -> int:
    tag = row.select_one("input.cid")
    if tag is not None:
        return int(str(tag["value"]))
    link = _require(row, "input.link_value")
    match = re.search(r"cid=(\d+)", str(link["value"]))
    if match is None:
        raise ValueError("cid が見つかりません")
    return int(match.group(1))


def _parse_monster(row: Tag, attribute: str) -> ParsedMonster:
    masters.lookup("attributes", attribute)

    info = _require(row, ".card_info_species_and_other_item").get_text()
    species, *monster_types = re.sub(r"[\s【】]", "", info).split("／")
    masters.lookup("species", species)
    for monster_type in monster_types:
        masters.lookup("monster_types", monster_type)

    level = rank = link = None
    level_rank = row.select_one(".box_card_level_rank")
    if level_rank is not None:
        value = _int(_text(level_rank))
        if "rank" in level_rank.get_attribute_list("class"):
            rank = value
        else:
            level = value

    link_markers: tuple[str, ...] = ()
    link_tag = row.select_one(".box_card_linkmarker")
    if link_tag is not None:
        link = _int(_text(link_tag))
        image = _require(link_tag, "img")
        match = _LINK_IMAGE_RE.search(str(image.get("src", "")))
        if match is None:
            raise ValueError("リンクマーカー画像を解釈できません")
        try:
            link_markers = tuple(masters.LINK_DIGIT_TO_DIRECTION[d] for d in match.group(1))
        except KeyError as exc:
            raise ValueError(f"未知のリンクマーカーです: {exc}") from None
        if len(link_markers) != link:
            raise ValueError(f"リンクマーカー数 {len(link_markers)} がリンク {link} と一致しません")

    if sum(v is not None for v in (level, rank, link)) != 1:
        raise ValueError("レベル・ランク・リンクのいずれか1つだけが必要です")

    atk_raw = _stat(row.select_one(".atk_power"), "攻撃力")
    def_raw = None if link is not None else _stat(row.select_one(".def_power"), "守備力")

    pendulum_scale = pendulum_text = None
    if row.select_one(".box_card_pen_info") is not None:
        pendulum_scale = _int(_text(row.select_one(".box_card_pen_scale")))
        pen_effect = row.select_one(".box_card_pen_effect")
        pendulum_text = clean_text(pen_effect.get_text()) if pen_effect is not None else None
        pendulum_text = pendulum_text or None

    return ParsedMonster(
        attribute=attribute,
        species=species,
        monster_types=tuple(monster_types),
        level=level,
        rank=rank,
        link=link,
        link_markers=link_markers,
        atk=_int(atk_raw),
        atk_raw=atk_raw,
        def_=_int(def_raw),
        def_raw=def_raw,
        pendulum_scale=pendulum_scale,
        pendulum_text=pendulum_text,
    )


def parse_row(row: Tag) -> ParsedCard:
    """Parse one ``.t_row`` element. Raises CardParseError on any problem."""
    cid: int | None = None
    name: str | None = None
    try:
        cid = _cid(row)
        name = _text(row.select_one(".card_name"))
        if name is None:
            raise ValueError("カード名がありません")
        attribute = _text(row.select_one(".box_card_attribute span"))
        if attribute is None:
            raise ValueError("属性・カード種類がありません")
        text_tag = row.select_one(".box_card_text")
        text = clean_text(text_tag.get_text()) if text_tag is not None else None

        if attribute in _SPELL_TRAP:
            effect = _text(row.select_one(".box_card_effect span")) or "通常"
            masters.lookup("spell_trap_effects", effect)
            return ParsedCard(
                cid=cid,
                name=name,
                ruby=_text(row.select_one(".card_ruby")),
                card_type=cast(CardType, attribute),
                text=text or None,
                spell_trap_effect=effect,
                monster=None,
            )

        return ParsedCard(
            cid=cid,
            name=name,
            ruby=_text(row.select_one(".card_ruby")),
            card_type="モンスター",
            text=text or None,
            spell_trap_effect=None,
            monster=_parse_monster(row, attribute),
        )
    except CardParseError:
        raise
    except (masters.UnknownMasterValueError, ValueError, KeyError) as exc:
        raise CardParseError(str(exc), cid=cid, name=name) from exc


def parse_page(source: str) -> ParsedPage:
    """Parse a search result page.

    Returns an empty page for "no data" responses and raises SessionExpiredError when
    the response is neither a list nor a "no data" page.
    """
    soup = BeautifulSoup(source, "html.parser")
    card_list = soup.select_one("#card_list")
    if card_list is None:
        if soup.select_one(".no_data") is not None:
            return ParsedPage(cards=(), total_count=None)
        raise SessionExpiredError("検索結果の一覧が含まれていません (セッション切れの可能性)")

    total_count = None
    match = _TOTAL_RE.search(soup.get_text())
    if match is not None:
        total_count = int(match.group(1).replace(",", ""))

    rows = card_list.select(":scope > .t_row")
    return ParsedPage(cards=tuple(parse_row(row) for row in rows), total_count=total_count)
