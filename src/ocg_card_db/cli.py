"""Command line interface: ``ocg-card-db fetch``."""

import argparse
import os
import re
import sys
from collections.abc import Sequence

import psycopg
from dotenv import find_dotenv, load_dotenv

from ocg_card_db import sync
from ocg_card_db.client import OfficialDbClient
from ocg_card_db.parser import parse_page
from ocg_card_db.progress import LineProgress, RichProgress, print_summary
from ocg_card_db.rate_limit import RateLimiter
from ocg_card_db.repository import CardRepository, PostgresCardRepository, RepositoryError

MIN_INTERVAL = 1.0
DEFAULT_INTERVAL = 3.0

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2
EXIT_DB_UNAVAILABLE = 3
EXIT_INTERRUPTED = 130


def _interval(value: str) -> float:
    try:
        seconds = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"数値を指定してください: {value!r}") from None
    if seconds < MIN_INTERVAL:
        raise argparse.ArgumentTypeError(f"{MIN_INTERVAL} 秒以上を指定してください: {value}")
    return seconds


def _positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"整数を指定してください: {value!r}") from None
    if number < 1:
        raise argparse.ArgumentTypeError(f"1 以上を指定してください: {value}")
    return number


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ocg-card-db", description="遊戯王OCGカードDBツール")
    sub = parser.add_subparsers(dest="command", required=True)
    fetch = sub.add_parser("fetch", help="公式カードDBから新しい順にカードを取得して格納する")
    fetch.add_argument(
        "--full", action="store_true", help="既存カードに到達しても止めず全件を走査する"
    )
    fetch.add_argument(
        "--interval",
        type=_interval,
        default=DEFAULT_INTERVAL,
        help=f"リクエストの最小間隔 (秒, 既定 {DEFAULT_INTERVAL}, 下限 {MIN_INTERVAL})",
    )
    fetch.add_argument("--max-pages", type=_positive_int, default=None, help="取得ページ数の上限")
    fetch.add_argument(
        "--database-url",
        default=None,
        help="接続文字列 (省略時は環境変数 DATABASE_URL。.env からも読み込む)",
    )
    fetch.add_argument("--no-progress", action="store_true", help="進捗バーを表示しない")

    cards = sub.add_parser("cards", help="カードをテキストとプロパティで検索する")
    cards.add_argument("--database-url", default=None, help="接続文字列 (省略時は DATABASE_URL)")
    csub = cards.add_subparsers(dest="cards_command", required=True)
    se = csub.add_parser("search", help="テキストの正規表現とプロパティで検索する (新しい順)")
    se.add_argument(
        "pattern", nargs="?", default=None, help="名前・テキストのどこかに当たる正規表現"
    )
    se.add_argument(
        "--text", action="append", default=[], help="テキストに当たる正規表現 (複数は and)"
    )
    se.add_argument("--not-text", action="append", default=[], help="テキストに当たらない正規表現")
    se.add_argument(
        "--name", action="append", default=[], help="カード名か読み (ルビ) に当たる正規表現"
    )
    se.add_argument("--not-name", action="append", default=[], help="カード名に当たらない正規表現")
    se.add_argument(
        "--type", action="append", default=[], help="モンスター / 魔法 / 罠 (monster 等も可)"
    )
    se.add_argument(
        "--spell-trap-type", action="append", default=[], help="通常 / 速攻 / 永続 / 装備 等"
    )
    se.add_argument("--attribute", action="append", default=[], help="光 / 闇 / … (複数は or)")
    se.add_argument("--race", action="append", default=[], help="戦士 / ドラゴン / … (複数は or)")
    se.add_argument(
        "--monster-type", action="append", default=[], help="チューナー / シンクロ 等 (複数は and)"
    )
    se.add_argument("--not-monster-type", action="append", default=[], help="含まない種類")
    for key in ("level", "rank", "link", "atk", "defense", "scale"):
        se.add_argument(f"--{key}", default=None, help="5、5-8、7-、-4 のような範囲")
    se.add_argument("--extra-deck", action="store_true", help="EXデッキのモンスターだけ")
    se.add_argument("--main-deck", action="store_true", help="メインデッキのカードだけ")
    se.add_argument(
        "--timing-miss", action="store_true", help="タイミングを逃し得る誘発効果を持つカードだけ"
    )
    se.add_argument("--full", action="store_true", help="当たった行だけでなくテキスト全文を示す")
    se.add_argument("--limit", type=_positive_int, default=30)
    sh = csub.add_parser("show", help="カードのプロパティとテキスト全文を効果ごとに示す")
    sh.add_argument("names", nargs="+", help="カード名 (複数可)")
    dk = csub.add_parser("deck", help="デッキレシピのカードとプロパティを示す")
    dk.add_argument("path", help="デッキレシピ (YAML か保存した HTML)")
    csub.add_parser(
        "trends", help="人気デッキランキング (取り込んだもの) とその主な採用カードを示す"
    )
    se.add_argument(
        "--adopted", action="store_true", help="集めた公開デッキに採用例があるカードだけ"
    )
    se.add_argument(
        "--not-adopted", action="store_true", help="集めた公開デッキに採用例がないカードだけ"
    )
    se.add_argument(
        "--adopted-in",
        action="append",
        default=[],
        help="この正規表現に当たるテーマ (ランキングの名前) のデッキに採用例があるカードだけ",
    )

    decks = sub.add_parser("decks", help="公式DBの公開デッキレシピを集める")
    decks.add_argument("--database-url", default=None, help="接続文字列 (省略時は DATABASE_URL)")
    dsub = decks.add_subparsers(dest="decks_command", required=True)
    df = dsub.add_parser(
        "fetch", help="人気デッキランキングと、上位のテーマのトーナメントデッキを取り込む"
    )
    df.add_argument("--top", type=_positive_int, default=30, help="ランキングの上位何件のテーマか")
    df.add_argument("--per-category", type=_positive_int, default=5, help="テーマごとのデッキ数")
    df.add_argument(
        "--exclude-owner", action="append", default=[], help="取り込まないデッキの作成者 (cgid)"
    )
    df.add_argument("--scan", type=_positive_int, default=15, help="テーマごとに開くデッキの上限")
    df.add_argument("--rank", type=int, action="append", default=[], help="このランクだけ取り込む")
    df.add_argument(
        "--interval",
        type=_interval,
        default=DEFAULT_INTERVAL,
        help=f"リクエストの最小間隔 (秒, 既定 {DEFAULT_INTERVAL}, 下限 {MIN_INTERVAL})",
    )
    return parser


def connect_repository(database_url: str) -> CardRepository:
    """Connect to PostgreSQL and make sure the schema exists."""
    conn = psycopg.connect(database_url, autocommit=True)
    repo = PostgresCardRepository(conn)
    repo.apply_schema()
    return repo


def load_env_file() -> None:
    """Load ``.env`` from the current directory (or a parent) without overriding the env."""
    path = find_dotenv(usecwd=True)
    if path:
        load_dotenv(path, override=False)


def resolve_database_url(option: str | None) -> str | None:
    """Return the connection string: ``--database-url`` first, then ``DATABASE_URL``.

    ``DATABASE_URL`` may come from the process environment or from a ``.env`` file;
    real environment variables take precedence over the file.
    """
    if option:
        return option
    load_env_file()
    return os.environ.get("DATABASE_URL") or None


def create_client(interval: float) -> sync.PageSource:
    return OfficialDbClient(RateLimiter(interval))


def run_fetch(args: argparse.Namespace) -> int:
    database_url = resolve_database_url(args.database_url)
    if not database_url:
        print(
            "エラー: 接続情報がありません。"
            "環境変数 DATABASE_URL (.env ファイルでも可) を設定するか、"
            "--database-url オプションで接続文字列を指定してください",
            file=sys.stderr,
        )
        return EXIT_USAGE

    try:
        repo = connect_repository(database_url)
    except (psycopg.Error, RepositoryError) as exc:
        print(f"エラー: ローカルDBに接続できません: {exc}", file=sys.stderr)
        return EXIT_DB_UNAVAILABLE

    client = create_client(args.interval)
    use_bar = not args.no_progress and sys.stderr.isatty()
    reporter = RichProgress() if use_bar else LineProgress()
    with reporter:
        result = sync.run(
            client, parse_page, repo, full=args.full, max_pages=args.max_pages, progress=reporter
        )
    print_summary(result)
    if result.stop_reason == "error":
        return EXIT_ERROR
    if result.stop_reason == "interrupted":
        return EXIT_INTERRUPTED
    return EXIT_OK


def run_cards(args: argparse.Namespace) -> int:
    from ocg_card_db import search

    database_url = resolve_database_url(args.database_url)
    if not database_url:
        print("エラー: 接続情報がありません (DATABASE_URL か --database-url)", file=sys.stderr)
        return EXIT_USAGE
    from ocg_card_db import public_decks

    try:
        with psycopg.connect(database_url) as conn:
            cards = search.load_cards(conn)
            adoption = public_decks.load_adoption(conn)
            trends = search.load_trends(conn) if args.cards_command == "trends" else []
    except psycopg.Error as exc:
        print(f"エラー: ローカルDBに接続できません: {exc}", file=sys.stderr)
        return EXIT_DB_UNAVAILABLE
    try:
        if args.cards_command == "search":
            return search.run_search(args, cards, adoption)
        if args.cards_command == "show":
            return search.run_show(args, cards, adoption)
        if args.cards_command == "trends":
            return search.run_trends(trends, cards)
        return search.run_deck(args, cards, adoption)
    except (ValueError, re.error) as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return EXIT_USAGE


def run_decks(args: argparse.Namespace) -> int:
    from ocg_card_db import public_decks

    database_url = resolve_database_url(args.database_url)
    if not database_url:
        print("エラー: 接続情報がありません (DATABASE_URL か --database-url)", file=sys.stderr)
        return EXIT_USAGE
    client = public_decks.DeckSiteClient(RateLimiter(args.interval))
    trends, decks = public_decks.collect(
        client,
        top=args.top,
        per_category=args.per_category,
        exclude_owners=args.exclude_owner,
        scan=args.scan,
        ranks=args.rank,
    )
    with psycopg.connect(database_url) as conn:
        public_decks.save(conn, trends, decks)
    print(f"取り込み: ランキング {len(trends)} 件、デッキ {len(decks)} 件")
    return EXIT_OK


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "fetch":
        return run_fetch(args)
    if args.command == "cards":
        return run_cards(args)
    if args.command == "decks":
        return run_decks(args)
    return EXIT_USAGE  # pragma: no cover - argparse enforces a subcommand
