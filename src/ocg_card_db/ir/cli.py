"""``ocg-card-db ir ...`` subcommands (specs/002-effect-ir/contracts/cli.md)."""

import argparse
import sys
from collections.abc import Callable
from pathlib import Path

import psycopg

from ocg_card_db.ir.repository import IRRepository, PostgresIRRepository
from ocg_card_db.repository import PostgresCardRepository, RepositoryError

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2
EXIT_DB_UNAVAILABLE = 3
EXIT_STOPPED = 4
EXIT_EVAL_FAILED = 5
EXIT_INTERRUPTED = 130

DEFAULT_PILOT = Path("pilot/pilot_set.yaml")
DEFAULT_GOLD = Path("evals/effect_ir/gold")
DEFAULT_CASES = Path("evals/effect_ir/cases.yaml")
DEFAULT_MODEL = "opus"


def _positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"整数を指定してください: {value!r}") from None
    if number < 1:
        raise argparse.ArgumentTypeError(f"1 以上を指定してください: {value}")
    return number


def add_ir_parser(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    ir = sub.add_parser("ir", help="カード効果の構造化表現 (Effect IR) を扱う")
    ir.add_argument("--database-url", default=None, help="接続文字列 (省略時は DATABASE_URL)")
    cmds = ir.add_subparsers(dest="ir_command", required=True)

    ex = cmds.add_parser("extract", help="効果表現を抽出して格納する")
    ex.add_argument("--pilot", type=Path, default=DEFAULT_PILOT, help="パイロット集合の定義")
    ex.add_argument("--card", action="append", default=[], help="カード名 (複数指定可)")
    ex.add_argument(
        "--since-card",
        default=None,
        help="このカード以降に登録されたカード (cid がこのカード以上) を新しい順に対象にする",
    )
    ex.add_argument(
        "--model", default=DEFAULT_MODEL, help=f"claude -p のモデル (既定 {DEFAULT_MODEL})"
    )
    ex.add_argument("--batch-size", type=_positive_int, default=5, help="1回の呼び出しの枚数")
    ex.add_argument("--concurrency", type=_positive_int, default=2, help="同時に実行する呼び出し数")
    ex.add_argument(
        "--reextract",
        choices=("changed", "all-unreviewed", "patterns"),
        default="changed",
        help="再抽出の対象 (既定 changed。patterns は --pattern の型を含むカードだけ)",
    )
    ex.add_argument(
        "--pattern",
        action="append",
        default=[],
        help="--reextract patterns の型の名前 (目録の name。複数指定可。先に ir inventory --save)",
    )
    ex.add_argument(
        "--budget",
        type=float,
        default=None,
        help="利用枠の換算額の上限 (指定すると確認なしで、回に分けて自律的に実行する)",
    )
    ex.add_argument("--round-calls", type=_positive_int, default=10, help="1回あたりの呼び出し数")
    ex.add_argument(
        "--wait-minutes", type=float, default=30.0, help="利用枠の上限で止まったときに待つ分数"
    )
    ex.add_argument("--max-waits", type=int, default=16, help="待って再開する回数の上限")
    ex.add_argument("--yes", action="store_true", help="実行前の確認を省略する")
    ex.add_argument("--dry-run", action="store_true", help="対象と見込みだけを表示する")
    ex.add_argument("--no-progress", action="store_true", help="進捗バーを表示しない")
    ex.add_argument(
        "--gold", type=Path, default=DEFAULT_GOLD, help="見本に使う正解データのディレクトリ"
    )
    ex.add_argument("--examples", type=int, default=3, help="指示に含める見本の数 (0 で見本なし)")

    st = cmds.add_parser("status", help="状態ごとの件数と一覧を表示する")
    st.add_argument("--pilot", type=Path, default=DEFAULT_PILOT)
    st.add_argument(
        "--state",
        choices=("extracted", "needs_review", "failed", "reviewed", "stale"),
        default=None,
    )

    rv = cmds.add_parser("review", help="人手レビューの書き出しと読み込み")
    rvc = rv.add_subparsers(dest="review_command", required=True)
    rex = rvc.add_parser("export", help="効果表現を JSON ファイルに書き出す")
    target = rex.add_mutually_exclusive_group(required=True)
    target.add_argument("--card", action="append", default=None)
    target.add_argument("--state", choices=("needs_review", "extracted", "failed", "reviewed"))
    rex.add_argument("--out", type=Path, required=True)
    rim = rvc.add_parser("import", help="修正した JSON を確認済みとして読み込む")
    rim.add_argument("paths", type=Path, nargs="+")
    rim.add_argument("--as-gold", action="store_true", help="正解データにも書き出す")
    rim.add_argument("--gold", type=Path, default=DEFAULT_GOLD)

    ev = cmds.add_parser("eval", help="正解データと評価ケースで評価する")
    ev.add_argument("--gold", type=Path, default=DEFAULT_GOLD)
    ev.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    ev.add_argument("--strict", action="store_true", help="評価ケースが不合格なら終了コード5")
    ev.add_argument("--json", action="store_true")
    ev.add_argument(
        "--fresh",
        action="store_true",
        help="正解データのカードを --model で抽出し直して比べる (保存済みの結果は変えない)",
    )
    ev.add_argument("--model", default=DEFAULT_MODEL, help="--fresh で使うモデル")
    ev.add_argument("--examples", type=int, default=3, help="--fresh の見本の数")
    ev.add_argument("--batch-size", type=_positive_int, default=5)
    ev.add_argument("--concurrency", type=_positive_int, default=2)
    ev.add_argument("--yes", action="store_true", help="--fresh の実行前の確認を省略する")
    ev.add_argument(
        "--save-dir", type=Path, default=None, help="--fresh で抽出し直した結果の保存先"
    )
    ev.add_argument(
        "--compare-dir",
        type=Path,
        default=None,
        help="保存した抽出結果を正解データと比べ直す (呼び出しなし)",
    )

    se = cmds.add_parser("search", help="役割でカードを検索する")
    se.add_argument("query", help="クエリの YAML/JSON ファイル、または JSON 文字列")
    se.add_argument("--limit", type=_positive_int, default=50)
    se.add_argument("--json", action="store_true")
    se.add_argument("--no-text", action="store_true", help="カードテキストの該当箇所を表示しない")

    ma = cmds.add_parser("match", help="資源を照合する")
    ma.add_argument("--card", required=True)
    ma.add_argument("--effect", required=True, help="効果のラベル (1, 2, P1 など)")
    ma.add_argument("--part", default=None, help="action:N, cost:N, event, condition")
    ma.add_argument(
        "--direction",
        choices=("consumers", "producers", "simultaneous", "responders"),
        default="consumers",
    )
    ma.add_argument(
        "--context",
        action="append",
        default=[],
        help="文脈のカード名 (デッキやエンジン、複数指定可)。順位付けに使う",
    )
    ma.add_argument(
        "--deck", type=Path, default=None, help="文脈にするデッキレシピ (YAML か保存した HTML)"
    )
    ma.add_argument(
        "--restrict",
        action="append",
        default=[],
        help="使った効果「カード名:効果番号」(複数指定可)。その制約に反するカードを下げる",
    )
    ma.add_argument("--limit", type=_positive_int, default=50)
    ma.add_argument("--json", action="store_true")
    ma.add_argument("--no-text", action="store_true", help="カードテキストの該当箇所を表示しない")

    mf = cmds.add_parser("materials", help="指定したカードを素材にできるEXモンスターを探す")
    mf.add_argument(
        "--card", action="append", required=True, help="手札・盤面のカード名 (複数指定可)"
    )
    mf.add_argument("--copies", type=_positive_int, default=1, help="各カードの枚数 (盤面なら1)")
    mf.add_argument(
        "--restrict", action="append", default=[], help="使った効果「カード名:効果番号」の制約"
    )
    mf.add_argument(
        "--context", action="append", default=[], help="デッキのカード名 (テーマのつながりで上げる)"
    )
    mf.add_argument(
        "--deck", type=Path, default=None, help="文脈にするデッキレシピ (YAML か保存した HTML)"
    )
    mf.add_argument("--all", action="store_true", help="召喚できないものも含めて表示する")
    mf.add_argument("--limit", type=_positive_int, default=50)
    mf.add_argument("--json", action="store_true")

    tx = cmds.add_parser("text", help="カード名・テキストを正規表現で検索する (全カード)")
    tx.add_argument("pattern", help="正規表現")
    tx.add_argument("--limit", type=_positive_int, default=30)

    dk = cmds.add_parser("deck", help="デッキレシピのカードと効果表現の状態を示す")
    dk.add_argument("path", type=Path, help="デッキレシピ (YAML か保存した HTML)")

    rf = cmds.add_parser("refs", help="カード・テーマを名前で指定し合うカードを示す")
    rf.add_argument("--card", required=True)
    rf.add_argument("--limit", type=_positive_int, default=50)

    sh = cmds.add_parser("show", help="カードの効果表現を読みやすい形で表示する")
    sh.add_argument("card", nargs="+", help="カード名 (複数指定可)")
    sh.add_argument("--text", action="store_true", help="カードテキストも表示する")
    sh.add_argument("--json", action="store_true")

    inv = cmds.add_parser("inventory", help="表現の型を棚卸しする (モデルは呼ばない)")
    inv.add_argument(
        "--catalog", type=Path, default=None, help="目録 (省略時は同梱の catalog.yaml)"
    )
    inv.add_argument("--pilot-only", action="store_true", help="パイロット集合だけを対象にする")
    inv.add_argument("--pilot", type=Path, default=DEFAULT_PILOT, help="パイロット集合の定義")
    inv.add_argument("--card", action="append", default=[], help="カード名 (複数指定可)")
    inv.add_argument(
        "--out",
        type=Path,
        default=Path.home() / ".cache" / "ocg-card-db" / "inventory",
        help="書き出し先 (カードテキストを含むので、リポジトリの外を指定する)",
    )
    inv.add_argument("--top", type=_positive_int, default=500, help="言い回しの一覧の件数")
    inv.add_argument(
        "--save",
        action="store_true",
        help="カードごとの型を DB に記録する (影響範囲の再抽出に使う。全カードのときだけ)",
    )


def connect(database_url: str) -> tuple[psycopg.Connection[tuple[object, ...]], IRRepository]:
    conn = psycopg.connect(database_url, autocommit=True)
    PostgresCardRepository(conn).apply_schema()
    repo = PostgresIRRepository(conn)
    repo.apply_schema()
    return conn, repo


Handler = Callable[[argparse.Namespace, IRRepository], int]


def _handlers() -> dict[str, Handler]:
    from ocg_card_db.ir import commands

    return {
        "extract": commands.run_extract,
        "status": commands.run_status,
        "review": commands.run_review,
        "eval": commands.run_eval,
        "search": commands.run_search,
        "match": commands.run_match,
        "show": commands.run_show,
        "materials": commands.run_materials,
        "text": commands.run_text,
        "refs": commands.run_refs,
        "deck": commands.run_deck,
        "inventory": commands.run_inventory,
    }


def run_ir(args: argparse.Namespace, database_url: str | None) -> int:
    if not database_url:
        print(
            "エラー: 接続情報がありません。環境変数 DATABASE_URL (.env でも可) を設定するか、"
            "--database-url を指定してください",
            file=sys.stderr,
        )
        return EXIT_USAGE
    try:
        conn, repo = connect(database_url)
    except (psycopg.Error, RepositoryError) as exc:
        print(f"エラー: ローカルDBに接続できません: {exc}", file=sys.stderr)
        return EXIT_DB_UNAVAILABLE
    try:
        return _handlers()[args.ir_command](args, repo)
    except KeyboardInterrupt:
        print("中断しました", file=sys.stderr)
        return EXIT_INTERRUPTED
    finally:
        conn.close()
