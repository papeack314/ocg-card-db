"""カード一覧の生HTMLを、1カード1dictに変換する。"""

import argparse
import html
import json
import re
from pathlib import Path

from bs4 import BeautifulSoup, Tag

# リンクマーカー画像名(link8462.png 等)の数字はテンキー配置の向き
LINK_DIRECTIONS = {
    "7": "左上", "8": "上", "9": "右上",
    "4": "左", "6": "右",
    "1": "左下", "2": "下", "3": "右下",
}


def decode_link_markers(image_name: str) -> list[str]:
    """'link8462' -> ['上', '左', '右', '下'] (数字の出現順を保持)。"""
    digits = re.fullmatch(r"link(\d+)", image_name)
    if not digits:
        raise ValueError(f"unexpected link marker image: {image_name}")
    return [LINK_DIRECTIONS[d] for d in digits.group(1)]


def _text(tag: Tag | None) -> str | None:
    return tag.get_text(strip=True) if tag else None


def _int(value: str | None) -> int | None:
    """'3000' -> 3000。'?' や '-' は None。"""
    m = re.search(r"\d+", value or "")
    return int(m.group()) if m else None


def _card_text(tag: Tag | None) -> str | None:
    """テキストは &lt;br&gt; が二重エスケープされているので改行に直す。"""
    if tag is None:
        return None
    raw = html.unescape(tag.get_text()).strip()
    raw = re.sub(r"<br\s*/?>", "\n", raw)
    return raw.replace("<hr>", "").strip()


def parse_row(row: Tag) -> dict:
    spec = row.select_one(".box_card_spec")
    attr = _text(spec.select_one(".box_card_attribute span"))
    effect = _text(spec.select_one(".box_card_effect span"))

    card = {
        "cid": int(row.select_one("input.cid")["value"])
        if row.select_one("input.cid")
        else int(re.search(r"cid=(\d+)", row.select_one("input.link_value")["value"]).group(1)),
        "name": _text(row.select_one(".card_name")),
        "ruby": _text(row.select_one(".card_ruby")),
        "attribute": attr,
        "text": _card_text(row.select_one(".box_card_text:not(.biko)")),
    }

    if attr in ("魔法", "罠"):
        card["card_type"] = attr
        card["spell_trap_effect"] = effect or "通常"  # 通常は表示なし
        return card

    card["card_type"] = "モンスター"
    # 【種族／その他項目…】
    info = re.sub(r"[\s【】]", "", row.select_one(".card_info_species_and_other_item").get_text())
    species, *items = info.split("／")
    card["species"] = species
    card["other_items"] = items

    lv = row.select_one(".box_card_level_rank")
    card["level"] = card["rank"] = None
    if lv:
        card["rank" if "rank" in lv["class"] else "level"] = _int(_text(lv.select_one("span")))

    link = row.select_one(".box_card_linkmarker")
    card["link"] = card["link_markers"] = None
    if link:
        card["link"] = _int(_text(link.select_one("span")))
        name = re.search(r"link_pc/(\w+)\.png", link.select_one("img")["src"]).group(1)
        card["link_markers"] = decode_link_markers(name)

    # 攻撃力・守備力: 数値が '?' の場合は None、生の表記も残す
    atk = _text(row.select_one(".atk_power"))
    dfn = _text(row.select_one(".def_power"))
    card["atk_raw"], card["def_raw"] = atk, dfn
    card["atk"], card["def"] = _int(atk), _int(dfn)

    card["pendulum_scale"] = card["pendulum_text"] = None
    if row.select_one(".box_card_pen_info"):
        card["pendulum_scale"] = _int(_text(row.select_one(".box_card_pen_scale")))
        card["pendulum_text"] = _card_text(row.select_one(".box_card_pen_effect"))
    return card


def parse_list(html_text: str) -> list[dict]:
    soup = BeautifulSoup(html_text, "html.parser")
    return [parse_row(r) for r in soup.select("#card_list > .t_row")]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--raw", type=Path, default=Path("data/raw"))
    ap.add_argument("--out", type=Path, default=Path("data/cards.jsonl"))
    args = ap.parse_args()

    cards = []
    for path in sorted(args.raw.glob("list_p*.html")):
        cards += parse_list(path.read_text(encoding="utf-8"))
    with args.out.open("w", encoding="utf-8") as f:
        for c in cards:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    print(f"{len(cards)} cards -> {args.out}")


if __name__ == "__main__":
    main()
