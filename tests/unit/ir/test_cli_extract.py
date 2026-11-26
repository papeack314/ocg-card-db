from collections.abc import Sequence
from pathlib import Path

import pytest

from ocg_card_db.cli import build_parser
from ocg_card_db.ir import commands
from ocg_card_db.ir.extractor import BatchItem, ExtractResult
from ocg_card_db.ir.model import CardBody
from ocg_card_db.ir.repository import CardRecord, InMemoryIRRepository

EFFECT = "①：発動できる。カードを１枚ドローする。"


class FakeExtractor:
    model = "fake"

    def __init__(self, outcome: str = "success") -> None:
        self.outcome = outcome
        self.calls = 0

    def extract(self, batch: Sequence[BatchItem]) -> ExtractResult:
        self.calls += 1
        if self.outcome != "success":
            return ExtractResult(self.outcome)  # type: ignore[arg-type]
        bodies = {
            i.card.cid: CardBody.model_validate(
                {"cid": i.card.cid, "effects": [{"label": "1", "kind": "ignition"}]}
            )
            for i in batch
        }
        return ExtractResult("success", bodies=bodies)


@pytest.fixture
def repo() -> InMemoryIRRepository:
    cards = [
        CardRecord(i, f"架空{i}", EFFECT, None, "a" * 64, "monster", frozenset({"効果"}))
        for i in (1, 2, 3)
    ]
    return InMemoryIRRepository(cards)


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeExtractor:
    extractor = FakeExtractor()
    monkeypatch.setattr(commands, "make_extractor", lambda model, examples=(): extractor)
    return extractor


def parse(*argv: str) -> object:
    return build_parser().parse_args(["ir", *argv])


def test_extract_parser_defaults() -> None:
    args = parse("extract")
    assert args.model == "opus" and args.batch_size == 5 and args.concurrency == 2  # type: ignore[attr-defined]
    assert args.reextract == "changed"  # type: ignore[attr-defined]
    with pytest.raises(SystemExit):
        parse("extract", "--batch-size", "0")


def test_dry_run_does_not_call(
    repo: InMemoryIRRepository, fake: FakeExtractor, capsys: pytest.CaptureFixture[str]
) -> None:
    code = commands.run_extract(parse("extract", "--card", "架空1", "--dry-run"), repo)  # type: ignore[arg-type]
    assert code == 0 and fake.calls == 0
    out = capsys.readouterr().out
    assert "対象: 1 枚" in out and "推定 (実績なし)" in out


def test_unknown_card_is_usage_error(
    repo: InMemoryIRRepository, fake: FakeExtractor, capsys: pytest.CaptureFixture[str]
) -> None:
    code = commands.run_extract(parse("extract", "--card", "幻"), repo)  # type: ignore[arg-type]
    assert code == 2 and "幻" in capsys.readouterr().err


def test_confirmation_no_does_nothing(
    repo: InMemoryIRRepository, fake: FakeExtractor, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("builtins.input", lambda prompt: "n")
    code = commands.run_extract(parse("extract", "--card", "架空1"), repo)  # type: ignore[arg-type]
    assert code == 0 and fake.calls == 0 and repo.stored() == {}


def test_extract_and_status(
    repo: InMemoryIRRepository,
    fake: FakeExtractor,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    args = parse("extract", "--card", "架空1", "--card", "架空2", "--yes", "--gold", str(tmp_path))
    assert commands.run_extract(args, repo) == 0  # type: ignore[arg-type]
    assert fake.calls == 1
    assert "成功 2" in capsys.readouterr().out
    status = parse("status", "--pilot", str(tmp_path / "none.yaml"), "--state", "extracted")
    assert commands.run_status(status, repo) == 0  # type: ignore[arg-type]
    out = capsys.readouterr().out
    assert "成功 2" in out and "架空1" in out


def test_stopped_exit_code(
    repo: InMemoryIRRepository, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        commands, "make_extractor", lambda model, examples=(): FakeExtractor("rate_limited")
    )
    args = parse("extract", "--card", "架空1", "--yes", "--gold", str(tmp_path))
    assert commands.run_extract(args, repo) == 4  # type: ignore[arg-type]
    assert repo.stored() == {}


def test_patterns_mode_needs_known_pattern_names(
    repo: InMemoryIRRepository, fake: FakeExtractor, capsys: pytest.CaptureFixture[str]
) -> None:
    run = commands.run_extract
    assert run(parse("extract", "--card", "架空1", "--reextract", "patterns"), repo) == 2  # type: ignore[arg-type]
    assert "--pattern" in capsys.readouterr().err
    argv = ("extract", "--card", "架空1", "--reextract", "patterns", "--pattern", "nope")
    assert run(parse(*argv), repo) == 2  # type: ignore[arg-type]
    assert "nope" in capsys.readouterr().err
    assert run(parse("extract", "--card", "架空1", "--pattern", "draw"), repo) == 2  # type: ignore[arg-type]


def test_budget_runs_without_asking_and_reports_rounds(
    repo: InMemoryIRRepository,
    fake: FakeExtractor,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def never(_prompt: str) -> str:
        raise AssertionError("must not ask")

    monkeypatch.setattr("builtins.input", never)
    argv = ("extract", "--card", "架空1", "--card", "架空2", "--budget", "5", "--batch-size", "1")
    code = commands.run_extract(parse(*argv), repo)  # type: ignore[arg-type]
    out = capsys.readouterr().out
    assert code == 0 and fake.calls == 2
    assert "回  処理" in out and "完了" in out
    assert len(repo.extraction_runs) == 1


def test_since_card_selects_newer_cards_newest_first() -> None:
    import argparse

    from ocg_card_db.ir.commands import select_cards
    from ocg_card_db.ir.repository import CardRecord

    cards = [CardRecord(cid, f"札{cid}", "効果", None, "h" * 64, "spell") for cid in (5, 9, 7, 3)]
    args = argparse.Namespace(since_card="札7", card=[], pilot=None)
    selected = select_cards(args, cards)
    assert selected is not None
    assert [c.cid for c in selected] == [9, 7]
    both = argparse.Namespace(since_card="札7", card=["札5"], pilot=None)
    assert select_cards(both, cards) is None
    assert select_cards(argparse.Namespace(since_card="無い札", card=[], pilot=None), cards) is None
