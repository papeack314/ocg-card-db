"""公式のリミットレギュレーション (禁止・制限・準制限) を取り込み、カードの枚数の上限を引く。

使い方 (リポジトリのルートで):

    python3 .claude/skills/limit-regulation/scripts/limit_regulation.py latest
    python3 .claude/skills/limit-regulation/scripts/limit_regulation.py fetch            # 最新版
    python3 .claude/skills/limit-regulation/scripts/limit_regulation.py fetch --list 202610
    python3 .claude/skills/limit-regulation/scripts/limit_regulation.py check 灰流うらら 増殖するG
    python3 .claude/skills/limit-regulation/scripts/limit_regulation.py deck <レシピの Markdown>

fetch は knowledge/regulation/<適用日>.md を書く。check と deck は、保存したリストのうち、
今日までに適用されているいちばん新しいものを使う (--file で指定もできる)。
リストにないカードは3枚まで。
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import re
import unicodedata
import urllib.request
from pathlib import Path

BASE = "https://www.yugioh-card.com/japan/event/limitregulation/"
OUT_DIR = Path("knowledge/regulation")
UA = "Mozilla/5.0 (compatible; ocg-card-db limit-regulation)"

SECTIONS = {"禁止カード": ("禁止", 0), "制限カード": ("制限", 1), "準制限カード": ("準制限", 2)}
_H2 = re.compile(r"<h2>(.*?)（\d+枚）</h2>")
_ROW = re.compile(
    r'<td class="cell-ocg[^"]*">(.*?)</td>\s*<td class="cell-tcg">(.*?)</td>\s*'
    r'<td class="cell-update">(.*?)</td>',
    re.S,
)
_TITLE = re.compile(r"<h1><span>リミットレギュレーション (\d+)年(\d+)月(\d+)日適用リスト")
_LATEST = re.compile(r'href="\?list=(\d{6})"[^>]*>最新版')
_LISTS = re.compile(r"\?list=(\d{6})")


def get(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as res:
        return str(res.read().decode("utf-8"))


def text(s: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", s)).strip()


def norm(name: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", name))


def parse(page: str) -> tuple[str, dict[str, list[tuple[str, str, str]]]]:
    m = _TITLE.search(page)
    if not m:
        raise SystemExit("適用日が見つからない (ページの形が変わった可能性がある)")
    date = f"{int(m[1]):04d}-{int(m[2]):02d}-{int(m[3]):02d}"
    out: dict[str, list[tuple[str, str, str]]] = {}
    heads = list(_H2.finditer(page))
    for i, h in enumerate(heads):
        body = page[h.end() : heads[i + 1].start() if i + 1 < len(heads) else len(page)]
        out[text(h[1])] = [(text(a), text(b), text(c)) for a, b, c in _ROW.findall(body)]
    if not all(k in out for k in SECTIONS):
        raise SystemExit(f"見出しが足りない: {list(out)}")
    return date, out


def cmd_latest(_: argparse.Namespace) -> None:
    top = get(BASE)
    m = _LATEST.search(top)
    lists = sorted(set(_LISTS.findall(top)))
    print(f"最新版: {m[1] if m else '不明'}")
    print(f"新しい順の5つ: {', '.join(reversed(lists[-5:]))}")
    saved = sorted(p.stem for p in OUT_DIR.glob("*.md")) if OUT_DIR.exists() else []
    print(f"保存済み: {', '.join(saved) if saved else 'なし'}")


def cmd_fetch(args: argparse.Namespace) -> None:
    lid = args.list
    if not lid:
        m = _LATEST.search(get(BASE))
        if not m:
            raise SystemExit("トップページで最新版が見つからない")
        lid = m[1]
    url = f"{BASE}?list={lid}"
    date, secs = parse(get(url))
    lines = [
        f"# リミットレギュレーション ({date} 適用)",
        "",
        f"出典: {url} (取得日 {dt.date.today().isoformat()})。"
        "scripts/limit_regulation.py fetch の出力。手で直さない。",
        "リストにないカードは3枚まで。",
        "",
    ]
    for head, rows in secs.items():
        label = SECTIONS.get(head, (head, None))
        limit = f" (上限 {label[1]} 枚)" if label[1] is not None else ""
        lines += [f"## {head}{limit}", "", "| カード | 英語名 | 今回の変更 |", "|---|---|---|"]
        lines += [f"| {a} | {b} | {c} |" for a, b, c in rows]
        lines.append("")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / f"{date}.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    print(f"{path} を書いた: " + "、".join(f"{h} {len(r)}" for h, r in secs.items()))
    changed = [(h, a, c) for h, rows in secs.items() for a, _, c in rows if c]
    if changed:
        print("今回の変更:")
        for h, a, c in changed:
            print(f"  {h}: {a} ({c})")


def load(path: Path | None) -> tuple[Path, dict[str, tuple[str, int]]]:
    if path is None:
        today = dt.date.today().isoformat()
        cands = sorted(p for p in OUT_DIR.glob("*.md") if p.stem <= today)
        if not cands:
            raise SystemExit("保存したリストがない。先に fetch する")
        path = cands[-1]
    table: dict[str, tuple[str, int]] = {}
    sec: tuple[str, int] | None = None
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            head = re.sub(r" \(上限.*", "", line[3:])
            sec = SECTIONS.get(head)
        elif sec and line.startswith("| ") and not line.startswith(("| カード", "|---")):
            table[norm(line.split("|")[1])] = sec
    return path, table


def limit_of(table: dict[str, tuple[str, int]], name: str) -> tuple[str, int]:
    return table.get(norm(name), ("制限なし", 3))


def cmd_check(args: argparse.Namespace) -> None:
    path, table = load(args.file)
    print(f"({path} による)")
    for name in args.names:
        label, n = limit_of(table, name)
        print(f"{name}: {label} ({n} 枚まで)")


_CARD = re.compile(r"^- (.+?) ×(\d+)$")


def cmd_deck(args: argparse.Namespace) -> None:
    path, table = load(args.file)
    print(f"({path} による)")
    counts: dict[str, int] = {}
    for line in args.recipe.read_text(encoding="utf-8").splitlines():
        m = _CARD.match(line.strip())
        if m:
            counts[m[1]] = counts.get(m[1], 0) + int(m[2])
    hits = 0
    for name, c in counts.items():
        label, n = limit_of(table, name)
        if n < 3:
            mark = "  ← 上限を超える" if c > n else ""
            print(f"{name}: {c} 枚 / {label} ({n} 枚まで){mark}")
            hits += 1
    if not hits:
        print("禁止・制限・準制限のカードはない")


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("latest", help="公式の最新版と保存済みのリストを示す").set_defaults(f=cmd_latest)
    p = sub.add_parser("fetch", help="リストを取り込み knowledge/regulation/<適用日>.md に書く")
    p.add_argument("--list", help="YYYYMM (省略すると最新版)")
    p.set_defaults(f=cmd_fetch)
    p = sub.add_parser("check", help="カードの枚数の上限")
    p.add_argument("names", nargs="+")
    p.add_argument("--file", type=Path)
    p.set_defaults(f=cmd_check)
    p = sub.add_parser("deck", help="レシピ (deck_lists.py の出力) の制限カードと上限超え")
    p.add_argument("recipe", type=Path)
    p.add_argument("--file", type=Path)
    p.set_defaults(f=cmd_deck)
    args = ap.parse_args()
    args.f(args)


if __name__ == "__main__":
    main()
