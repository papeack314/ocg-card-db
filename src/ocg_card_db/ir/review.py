"""Human review: export IRs to JSON files and import corrected ones (FR-023, FR-024, R10)."""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from ocg_card_db.ir.evaluate import GoldError, load_gold_file, write_gold
from ocg_card_db.ir.model import CardEffectIR
from ocg_card_db.ir.pipeline import extractor_version
from ocg_card_db.ir.repository import CardRecord, IRRepository, StoredIR


class ReviewError(Exception):
    """A review file cannot be imported."""


def export(
    repo: IRRepository, cards: Sequence[CardRecord], out: Path
) -> list[tuple[CardRecord, StoredIR | None, Path]]:
    """Write ``<cid>.json`` for each card. Files never contain the card text."""
    stored = repo.stored([c.cid for c in cards])
    written = []
    for card in cards:
        row = stored.get(card.cid)
        ir = row.ir if row and row.ir else CardEffectIR(cid=card.cid, source_hash=card.content_hash)
        path = write_gold(ir, out)
        written.append((card, row, path))
    return written


def import_file(repo: IRRepository, path: Path, *, gold_dir: Path | None = None) -> CardEffectIR:
    try:
        ir = load_gold_file(path)
    except GoldError as exc:
        raise ReviewError(str(exc)) from exc
    cards = repo.load_cards([ir.cid])
    if not cards:
        raise ReviewError(f"{path}: ローカルDBにないカードです (cid={ir.cid})")
    if cards[0].content_hash != ir.source_hash:
        raise ReviewError(
            f"{path}: カードテキストが変わっています。"
            f"書き出し直してから修正してください (cid={ir.cid})"
        )
    repo.save_ir(
        ir,
        status="reviewed",
        extractor_version=extractor_version(),
        model=None,
        allow_overwrite_reviewed=True,
    )
    if gold_dir is not None:
        write_gold(ir, gold_dir)
    return ir


def run_review(args: argparse.Namespace, repo: IRRepository) -> int:
    if args.review_command == "export":
        all_cards = repo.load_cards()
        if args.card:
            by_name = {c.name: c for c in all_cards}
            missing = [n for n in args.card if n not in by_name]
            if missing:
                print(f"エラー: ローカルDBにないカード名: {', '.join(missing)}", file=sys.stderr)
                return 2
            cards = [by_name[n] for n in args.card]
        else:
            stored = repo.stored()
            by_cid = {c.cid: c for c in all_cards}
            cards = [by_cid[cid] for cid, row in sorted(stored.items()) if row.status == args.state]
        for card, row, path in export(repo, cards, args.out):
            print(f"== {card.name} (cid {card.cid}) → {path}")
            if row is not None:
                reasons = row.error or "; ".join(row.review_reasons) or "なし"
                print(f"状態: {row.status} / 理由: {reasons}")
            print(card.text)
            if card.pendulum_text:
                print("[ペンデュラム効果]")
                print(card.pendulum_text)
            print()
        print(f"{len(cards)} 枚を書き出しました")
        return 0

    gold_dir = args.gold if args.as_gold else None
    failures = 0
    for path in args.paths:
        try:
            ir = import_file(repo, path, gold_dir=gold_dir)
        except ReviewError as exc:
            print(f"エラー: {exc}", file=sys.stderr)
            failures += 1
            continue
        print(
            f"確認済みにしました: cid {ir.cid}" + (" (正解データにも書き出し)" if gold_dir else "")
        )
    return 1 if failures else 0
