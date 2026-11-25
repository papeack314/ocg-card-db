"""Implementations of the ``ocg-card-db ir`` subcommands."""

import argparse
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

from rich.console import Console
from rich.progress import BarColumn, MofNCompleteColumn, Progress, TextColumn, TimeElapsedColumn

from ocg_card_db.ir.extractor import ClaudeCliExtractor, Extractor
from ocg_card_db.ir.pilot import PilotError, load_pilot, resolve, resolve_names
from ocg_card_db.ir.pipeline import Pipeline, RunResult, estimate, known_names, plan
from ocg_card_db.ir.repository import CardRecord, IRRepository

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2
EXIT_STOPPED = 4
EXIT_EVAL_FAILED = 5


def err(message: str) -> None:
    print(message, file=sys.stderr)


def make_extractor(model: str, examples: Sequence[str] = ()) -> Extractor:
    return ClaudeCliExtractor(model, examples=examples)


def load_examples(repo: IRRepository, gold_dir: Path, limit: int) -> list[str]:
    """Few-shot examples built from gold data and the local card texts (T035)."""
    from ocg_card_db.ir.evaluate import build_examples

    return build_examples(repo, gold_dir, limit=limit)


def select_cards(
    args: argparse.Namespace, all_cards: Sequence[CardRecord]
) -> list[CardRecord] | None:
    """Resolve ``--card`` or the pilot set. Prints problems and returns None on failure."""
    if args.card:
        found, missing = resolve_names(args.card, all_cards)
        if missing:
            err("エラー: 次のカード名がローカルDBにありません:")
            for name in missing:
                err(f"  - {name}")
            return None
        wanted = set(found.values())
    else:
        try:
            pilot = load_pilot(args.pilot)
        except PilotError as exc:
            err(f"エラー: {exc}")
            return None
        resolution = resolve(pilot, all_cards)
        if resolution.unresolved:
            err("エラー: パイロット集合に解決できない名前があります:")
            for name in resolution.unresolved:
                err(f"  - {name}")
            return None
        wanted = set(resolution.cids)
    return [c for c in all_cards if c.cid in wanted]


def _minutes(seconds: float) -> str:
    if seconds <= 0:
        return "0 分"
    return f"約 {max(1, round(seconds / 60))} 分"


def _confirm(prompt: str) -> bool:
    try:
        return input(prompt).strip().lower() in ("y", "yes")
    except EOFError:
        return False


def print_result(result: RunResult) -> None:
    print(
        f"完了: 成功 {result.extracted} / 要レビュー {result.needs_review} / 失敗 {result.failed}"
        f" / 変更なし {result.unchanged}"
        f" (規則のみ {result.rules_only} 枚、呼び出し {result.calls} 回)"
    )
    for cid, error in result.failures[:10]:
        err(f"  失敗 cid={cid}: {error[:120]}")
    if result.stopped:
        err(
            f"抽出を途中で停止しました ({result.stop_reason})。"
            "時間をおいて同じコマンドを再実行すると、未完了のカードから再開します"
        )


def run_extract(args: argparse.Namespace, repo: IRRepository) -> int:
    all_cards = repo.load_cards()
    cards = select_cards(args, all_cards)
    if cards is None:
        return EXIT_USAGE
    work = plan(cards, repo.stored([c.cid for c in cards]), mode=args.reextract)
    est = estimate(len(work.llm), args.batch_size, args.concurrency, repo.recent_calls(args.model))
    basis = "実績の平均" if est.measured else "推定 (実績なし)"
    cost = f"、利用枠の換算 約 ${est.cost_usd_equiv:.2f}" if est.cost_usd_equiv is not None else ""
    print(
        f"対象: {work.total} 枚 (抽出 {len(work.llm)} 枚 / 効果なしのため規則のみ"
        f" {len(work.rules_only)} 枚 / 変更なし {len(work.unchanged)} 枚)、"
        f"見込み: 呼び出し {est.calls} 回・{_minutes(est.seconds)}{cost} [{basis}]"
    )
    if args.dry_run:
        return EXIT_OK
    if work.llm and not args.yes and not _confirm("続行しますか? [y/N] "):
        print("中止しました")
        return EXIT_OK

    extractor = make_extractor(args.model, load_examples(repo, args.gold, args.examples))
    pipeline = Pipeline(repo, extractor, known_names(all_cards))
    use_bar = not args.no_progress and sys.stderr.isatty()
    if use_bar:
        with Progress(
            TextColumn("[bold]抽出中"),
            BarColumn(),
            MofNCompleteColumn(),
            TimeElapsedColumn(),
            console=Console(stderr=True),
        ) as bar:
            task = bar.add_task("extract", total=len(work.llm) + len(work.rules_only))
            result = pipeline.run(
                work,
                batch_size=args.batch_size,
                concurrency=args.concurrency,
                progress=lambda done, total: bar.update(task, completed=done, total=total),
            )
    else:
        result = pipeline.run(work, batch_size=args.batch_size, concurrency=args.concurrency)
    print_result(result)
    return EXIT_STOPPED if result.stopped else EXIT_OK


def run_inventory(args: argparse.Namespace, repo: IRRepository) -> int:
    """Count expression types over card texts without calling a model (FR-050)."""
    from ocg_card_db.ir.inventory import (
        Catalog,
        CatalogError,
        inventory,
        unused_patterns,
        write_report,
    )

    try:
        catalog = Catalog.load(args.catalog)
    except (CatalogError, OSError) as exc:
        err(f"エラー: {exc}")
        return EXIT_USAGE
    all_cards = repo.load_cards()
    if args.pilot_only or args.card:
        selected = select_cards(args, all_cards)
        if selected is None:
            return EXIT_USAGE
        cards: Sequence[CardRecord] = selected
    else:
        cards = all_cards
    result = inventory(cards, catalog)
    summary, details = write_report(result, catalog, args.out, top=args.top)
    print(
        f"棚卸し: {result.cards} 枚・{result.sentences} 文 (目録の版 {catalog.version})、"
        f"どの型にも当たらない文 {result.unmatched} 文 ({result.unmatched_rate:.1%})"
    )
    counts = sorted(
        (
            (len(result.cards_by_pattern.get(p.name, ())), p.name, p.kind)
            for p in catalog.patterns
            if p.kind != "glue"
        ),
        reverse=True,
    )
    print("型ごとの出現枚数 (上位20):")
    for n, name, kind in counts[:20]:
        print(f"  {n:6d}  {name} ({kind})")
    unused = unused_patterns(result, catalog)
    if unused:
        print(f"一度も当たらない型: {', '.join(unused)}")
    print("当たらない言い回し (上位20、枚数):")
    for f in result.top_fragments(20):
        print(f"  {f.cards:6d}  {f.fragment}")
    print(f"集計: {summary}\n言い回しの一覧 (カードテキストを含む): {details}")
    return EXIT_OK


def run_status(args: argparse.Namespace, repo: IRRepository) -> int:
    all_cards = repo.load_cards()
    if args.pilot and Path(args.pilot).exists():
        args.card = None
        cards = select_cards(args, all_cards)
        if cards is None:
            return EXIT_USAGE
    else:
        stored_cids = set(repo.stored())
        cards = [c for c in all_cards if c.cid in stored_cids]
    stored = repo.stored([c.cid for c in cards])
    counts: Counter[str] = Counter()
    rows: list[tuple[str, CardRecord, str]] = []
    for card in cards:
        row = stored.get(card.cid)
        if row is None:
            state = "pending"
        elif row.source_hash != card.content_hash:
            state = "stale"
        else:
            state = row.status
        counts[state] += 1
        detail = ""
        if row is not None:
            detail = row.error or "; ".join(row.review_reasons)
        rows.append((state, card, detail))
    labels = {
        "extracted": "成功",
        "needs_review": "要レビュー",
        "failed": "失敗",
        "reviewed": "確認済み",
        "stale": "テキスト変更",
        "pending": "未抽出",
    }
    print(" / ".join(f"{labels[k]} {counts[k]}" for k in labels) + f" (計 {len(cards)} 枚)")
    if args.state:
        for state, card, detail in rows:
            if state == args.state:
                print(f"{card.cid}\t{card.name}\t{detail}")
    return EXIT_OK


def run_review(args: argparse.Namespace, repo: IRRepository) -> int:
    from ocg_card_db.ir.review import run_review as impl

    return impl(args, repo)


def run_eval(args: argparse.Namespace, repo: IRRepository) -> int:
    from ocg_card_db.ir.evaluate import run_eval as impl

    return impl(args, repo)


def run_search(args: argparse.Namespace, repo: IRRepository) -> int:
    from ocg_card_db.ir.query import run_search as impl

    return impl(args, repo)


def run_match(args: argparse.Namespace, repo: IRRepository) -> int:
    from ocg_card_db.ir.query import run_match as impl

    return impl(args, repo)
