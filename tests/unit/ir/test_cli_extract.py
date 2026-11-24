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
