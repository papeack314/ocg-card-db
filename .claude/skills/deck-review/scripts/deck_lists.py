"""公式DBのデッキのページ (保存した HTML) から、メイン・EX・サイドの一覧を Markdown にして出す。

knowledge/ には HTML を入れない (ページに利用者のアカウントの ID などが入っている)。この出力を
knowledge/decks/<デッキ>/recipes/<日付>_<名前>.md に保存する。

    python deck_lists.py tmp/20261220_レイズムーン.html --date 2026-12-20

`cards deck` と同じ表を読むが、枚数の前後の空白も許すので、サイドも読める。
"""

from __future__ import annotations

import argparse
import html
import re
from pathlib import Path

_TABLE = re.compile(
    r'<table id="(monster|spell|trap|extra|side)_list" class="deck_list">(.*?)</table>', re.S
)
_ROW = re.compile(r"<tr class='[^']*row'[^>]*>(.*?)</tr>", re.S)
_NAME = re.compile(r'<td class="card_name">\s*<div class="icon">\s*<span>(.*?)</span>', re.S)
_NUM = re.compile(r'<td class="num">\s*<span>\s*(\d+)\s*</span>', re.S)
_TITLE = re.compile(r'<meta name="description" content="([^"/]*)')
_SECTIONS = {
    "monster": "メイン",
    "spell": "メイン",
    "trap": "メイン",
    "extra": "EX",
    "side": "サイド",
}


def read(page: str) -> tuple[str, dict[str, list[tuple[str, int]]]]:
    title = _TITLE.search(page)
    parts: dict[str, list[tuple[str, int]]] = {"メイン": [], "EX": [], "サイド": []}
    for kind, body in _TABLE.findall(page):
        for row in _ROW.findall(body):
            name, num = _NAME.search(row), _NUM.search(row)
            if name and num:
                parts[_SECTIONS[kind]].append(
                    (html.unescape(name.group(1)).strip(), int(num.group(1)))
                )
    return (html.unescape(title.group(1)).strip() if title else ""), parts


def main() -> None:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("html", type=Path)
    p.add_argument(
        "--date", default="", help="この構築を使った日、または登録した日 (例 2026-12-20)"
    )
    args = p.parse_args()

    title, parts = read(args.html.read_text(encoding="utf-8"))
    if not any(parts.values()):
        raise SystemExit("デッキの一覧 (monster_list など) が見つからない")
    print(f"# {title}" + (f" ({args.date})" if args.date else ""))
    for section, cards in parts.items():
        print(f"\n## {section} ({sum(n for _, n in cards)}枚)\n")
        for name, n in cards:
            print(f"- {name} ×{n}")


if __name__ == "__main__":
    main()
