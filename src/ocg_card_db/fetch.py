"""公式カードDBの検索結果一覧(生HTML)を取得して保存する。

公式サイトの検索はサーバ側セッション依存のため、
sess=1 で検索を開始してから sess=2 以降でページを辿る。
"""

import argparse
import re
import time
from pathlib import Path

import requests

BASE = "https://www.db.yugioh-card.com/yugiohdb/card_search.action"
HEADERS = {"User-Agent": "Mozilla/5.0", "Accept-Language": "ja"}
# 指定URLと同じ条件: 発売日の新しい順、1999/1/1以降、100件/ページ
COMMON = {
    "mode": "1",
    "stype": "1",
    "link_m": "2",
    "othercon": "2",
    "releaseYStart": "1999",
    "releaseMStart": "1",
    "releaseDStart": "1",
    "sort": "21",
    "rp": "100",
    "request_locale": "ja",
}


def fetch_page(session: requests.Session, page: int) -> str:
    # page=1 は検索開始(sess=1)、2ページ目以降は結果をたどる(sess=2)
    params = {"ope": "1", "sess": "1" if page == 1 else "2", "page": str(page), **COMMON}
    r = session.get(BASE, params=params, headers=HEADERS, timeout=30)
    r.raise_for_status()
    # セッション切れ等でトップへリダイレクトされた場合はカード行が無い
    if 'class="t_row' not in r.text:
        raise RuntimeError(f"page {page}: カード一覧が含まれていません(セッション切れの可能性)")
    return r.text


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pages", type=int, default=5, help="取得するページ数(1ページ=100件)")
    ap.add_argument("--out", type=Path, default=Path("data/raw"))
    ap.add_argument("--interval", type=float, default=1.5, help="リクエスト間隔(秒)")
    args = ap.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    # Cookie(Incapsula等)を取得するため、検索ページを先に開く
    session.get(BASE, params={"wname": "CardSearch", "request_locale": "ja"}, headers=HEADERS, timeout=30)

    for page in range(1, args.pages + 1):
        if page > 1:
            time.sleep(args.interval)
        html = fetch_page(session, page)
        rows = html.count('<div class="t_row')
        total = re.search(r"([\d,]+)件", html)
        path = args.out / f"list_p{page:03d}.html"
        path.write_text(html, encoding="utf-8")
        print(f"page {page}: {rows} rows -> {path} (総件数表示: {total.group(1) if total else '?'}件)")


if __name__ == "__main__":
    main()
