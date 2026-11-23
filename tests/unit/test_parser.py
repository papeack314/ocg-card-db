import pytest

from ocg_card_db.models import ParsedCard, ParsedMonster
from ocg_card_db.parser import CardParseError, SessionExpiredError, clean_text, parse_page
from tests.conftest import load_fixture


@pytest.fixture(scope="module")
def cards() -> dict[str, ParsedCard]:
    page = parse_page(load_fixture("list_page.html"))
    return {c.name: c for c in page.cards}


def monster(cards: dict[str, ParsedCard], name: str) -> ParsedMonster:
    m = cards[name].monster
    assert m is not None
    return m


def test_total_count_and_row_count() -> None:
    page = parse_page(load_fixture("list_page.html"))
    assert page.total_count == 14408
    assert len(page.cards) == 17


def test_basic_fields(cards: dict[str, ParsedCard]) -> None:
    c = cards["海晶乙女トゥルースハート"]
    assert c.cid == 24019
    assert c.ruby == "マリンセストゥルースハート"
    assert c.card_type == "モンスター"
    assert c.spell_trap_effect is None


def test_spell_trap_effects(cards: dict[str, ParsedCard]) -> None:
    expected = {
        "ゴーストリック・アート": ("魔法", "速攻"),
        "ゴーストリック・ガーデン": ("魔法", "フィールド"),
        "方界覚": ("魔法", "永続"),
        "転生炎獣の神剣": ("魔法", "装備"),
        "竜の骸歌": ("魔法", "儀式"),
        "カオス・バリアンズ・チェンジ": ("魔法", "通常"),
        "ゴーストリック・フリーズ": ("罠", "永続"),
        "方界防陣": ("罠", "カウンター"),
        "海晶乙女神流": ("罠", "通常"),
    }
    for name, (card_type, effect) in expected.items():
        assert (cards[name].card_type, cards[name].spell_trap_effect) == (card_type, effect)
        assert cards[name].monster is None


def test_level_rank_link_are_exclusive(cards: dict[str, ParsedCard]) -> None:
    xyz = monster(cards, "ゴーストリックの妖狐")
    assert xyz.rank is not None
    assert xyz.level is None and xyz.link is None

    link = monster(cards, "海晶乙女トゥルースハート")
    assert (link.level, link.rank, link.link) == (None, None, 4)

    lv = monster(cards, "プチリュウ")
    assert lv.level is not None and lv.rank is None and lv.link is None


def test_link_markers(cards: dict[str, ParsedCard]) -> None:
    link = monster(cards, "海晶乙女トゥルースハート")
    # image link8613 -> keypad 8, 6, 1, 3
    assert link.link_markers == ("上", "右", "左下", "右下")
    assert len(link.link_markers) == link.link


def test_atk_def_values(cards: dict[str, ParsedCard]) -> None:
    ra = monster(cards, "暗黒の太陽神－ラーの翼神竜")
    assert (ra.atk, ra.atk_raw, ra.def_, ra.def_raw) == (None, "?", None, "?")

    link = monster(cards, "海晶乙女トゥルースハート")
    assert (link.atk, link.atk_raw, link.def_, link.def_raw) == (2800, "2800", None, None)

    normal = monster(cards, "プチリュウ")
    assert (normal.atk, normal.def_) == (600, 700)


def test_pendulum(cards: dict[str, ParsedCard]) -> None:
    pen = monster(cards, "終天獄神Ωヴィードリウム")
    assert pen.pendulum_scale == 11
    assert pen.pendulum_text is not None and pen.pendulum_text.startswith("①：EXデッキから")
    assert pen.level == 12
    assert monster(cards, "プチリュウ").pendulum_scale is None


def test_monster_types_keep_order(cards: dict[str, ParsedCard]) -> None:
    assert monster(cards, "終天獄神Ωヴィードリウム").monster_types == (
        "融合",
        "ペンデュラム",
        "効果",
    )
    assert monster(cards, "鬼神童鵄 タマヨリ").monster_types == ("チューナー", "効果")
    assert monster(cards, "プチリュウ").monster_types == ("通常",)
    assert monster(cards, "プチリュウ").species == "ドラゴン族"
    assert monster(cards, "プチリュウ").attribute == "風属性"


def test_text_line_breaks(cards: dict[str, ParsedCard]) -> None:
    text = cards["海晶乙女トゥルースハート"].text
    assert text is not None
    assert text.startswith("「マリンセス」モンスター２体以上\nこのカード名の")
    assert "<br>" not in text


def test_clean_text_removes_hr_and_br() -> None:
    assert clean_text("  a&lt;br&gt;b<br />c<hr>d  ") == "a\nb\ncd"


def test_empty_page() -> None:
    page = parse_page(load_fixture("list_empty.html"))
    assert page.cards == ()


def test_session_expired() -> None:
    with pytest.raises(SessionExpiredError):
        parse_page(load_fixture("session_expired.html"))


def test_unknown_species_raises_with_card_identity() -> None:
    with pytest.raises(CardParseError) as exc:
        parse_page(load_fixture("list_unknown_species.html"))
    message = str(exc.value)
    assert "テスト族" in message
    assert "ゴーストリック・スパンキー" in message
    assert exc.value.cid is not None
