"""Deck recipe parsing (fictional page fragments, no card text)."""

from pathlib import Path

import pytest

from ocg_card_db.decks import Deck, DeckCard, DeckParseError, load_deck, parse_deck_html


def _row(name: str, cid: int, num: int) -> str:
    return f"""
    <tr class='limited row' title="{name}">
      <td class="row_num">1</td>
      <td class="card_name">
        <div class="icon"><span>{name}</span></div>
        <input type="hidden" class="link_value"
          value="/yugiohdb/card_search.action?ope=2&cid={cid}&request_locale=ja">
      </td>
      <td class="num"><span>{num}</span></td>
    </tr>"""


HEAD = "<tr><th>見出し</th></tr>"
PAGE = f"""
<meta name="description" content="架空デッキ/ ">
<table id="monster_list" class="deck_list">{HEAD}{_row("架空の札", 1, 3)}</table>
<table id="spell_list" class="deck_list">{HEAD}{_row("架空&amp;魔法", 2, 1)}</table>
<table id="trap_list" class="deck_list"><tr><th>罠カード</th></tr></table>
<table id="extra_list" class="deck_list"><tr><th>EX</th></tr>{_row("架空竜", 3, 2)}</table>
<table id="side_list" class="deck_list"><tr><th>サイド</th></tr></table>
"""


def test_parse_deck_html_reads_sections_and_counts() -> None:
    deck = parse_deck_html(PAGE)
    assert deck.name == "架空デッキ"
    assert deck.main == [DeckCard(1, "架空の札", 3), DeckCard(2, "架空&魔法", 1)]
    assert deck.extra == [DeckCard(3, "架空竜", 2)]
    assert deck.side == []


def test_page_without_deck_list_is_an_error() -> None:
    with pytest.raises(DeckParseError):
        parse_deck_html("<html></html>")


def test_yaml_round_trip(tmp_path: Path) -> None:
    deck = Deck("架空", [DeckCard(1, "架空の札", 3)], [DeckCard(3, "架空竜", 1)])
    path = tmp_path / "deck.yaml"
    path.write_text(deck.to_yaml(), encoding="utf-8")
    assert load_deck(path) == deck
