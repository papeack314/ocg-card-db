"""Command line interface: ``ocg-card-db fetch`` and ``ocg-card-db ir ...``."""

import argparse
import os
import sys
from collections.abc import Sequence

import psycopg
from dotenv import find_dotenv, load_dotenv

from ocg_card_db import sync
from ocg_card_db.client import OfficialDbClient
from ocg_card_db.ir.cli import add_ir_parser, run_ir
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
    add_ir_parser(sub)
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


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "fetch":
        return run_fetch(args)
    if args.command == "ir":
        return run_ir(args, resolve_database_url(args.database_url))
    return EXIT_USAGE  # pragma: no cover - argparse enforces a subcommand
