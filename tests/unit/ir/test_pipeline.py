from collections.abc import Sequence
from typing import Any

from ocg_card_db.ir.extractor import BatchItem, ExtractResult
from ocg_card_db.ir.model import CardBody
from ocg_card_db.ir.pipeline import Pipeline, estimate, known_names, plan
from ocg_card_db.ir.repository import CallRecord, CardRecord, InMemoryIRRepository
from ocg_card_db.repository import RepositoryError

EFFECT = "①：発動できる。カードを１枚ドローする。"


def card(cid: int, text: str = EFFECT, h: str = "a") -> CardRecord:
    types = frozenset({"効果"}) if text == EFFECT else frozenset({"通常"})
    return CardRecord(cid, f"架空{cid}", text, None, h * 64, "monster", types)


def body(cid: int) -> CardBody:
    data: dict[str, Any] = {
        "cid": cid,
        "effects": [{"label": "1", "kind": "ignition", "actions": [{"verb": "draw"}]}],
    }
    return CardBody.model_validate(data)


class FakeExtractor:
    model = "fake"

    def __init__(self, outcomes: Sequence[str] = ()) -> None:
        self.outcomes = list(outcomes)
        self.batches: list[list[int]] = []

    def extract(self, batch: Sequence[BatchItem]) -> ExtractResult:
        cids = [i.card.cid for i in batch]
        self.batches.append(cids)
        outcome = self.outcomes.pop(0) if self.outcomes else "success"
        if outcome == "success":
            return ExtractResult("success", bodies={c: body(c) for c in cids}, duration_ms=100)
        if outcome == "partial":
            return ExtractResult("cid_mismatch", bodies={cids[0]: body(cids[0])}, error="x")
        return ExtractResult(outcome, error=outcome)  # type: ignore[arg-type]


def setup(n: int) -> tuple[list[CardRecord], InMemoryIRRepository]:
    cards = [card(i) for i in range(1, n + 1)]
    return cards, InMemoryIRRepository(cards)


def test_batches_and_counts() -> None:
    cards, repo = setup(7)
    cards.append(card(99, "翼のある架空のけもの。"))
    ex = FakeExtractor()
    pipe = Pipeline(repo, ex, known_names(cards), version="v1")
    seen: list[tuple[int, int]] = []
    result = pipe.run(
        plan(cards, repo.stored(), version="v1"),
        batch_size=3,
        concurrency=1,
        progress=lambda d, t: seen.append((d, t)),
    )
    assert ex.batches == [[1, 2, 3], [4, 5, 6], [7]]
    assert (result.extracted, result.rules_only, result.calls) == (7, 1, 3)
    assert seen[-1] == (8, 8)
    assert repo.stored()[99].ir is not None and repo.stored()[99].ir.effects == []  # type: ignore[union-attr]
    assert len(repo.calls) == 3


def test_rerun_without_changes_calls_nothing() -> None:
    cards, repo = setup(3)
    Pipeline(repo, FakeExtractor(), known_names(cards), version="v1").run(
        plan(cards, repo.stored(), version="v1")
    )
    ex = FakeExtractor()
    work = plan(cards, repo.stored(), version="v1")
    assert work.unchanged == (1, 2, 3) and work.llm == ()
    result = Pipeline(repo, ex, known_names(cards), version="v1").run(work)
    assert ex.batches == [] and result.unchanged == 3


def test_changed_text_and_failures_are_reextracted() -> None:
    cards, repo = setup(3)
    Pipeline(repo, FakeExtractor(["partial"]), known_names(cards), version="v1").run(
        plan(cards, repo.stored(), version="v1"), batch_size=3
    )
    assert [repo.stored()[c].status for c in (1, 2, 3)] == ["extracted", "failed", "failed"]
    cards[0] = card(1, h="b")
    work = plan(cards, repo.stored(), version="v1")
    assert [i.card.cid for i in work.llm] == [1, 2, 3]


def test_version_change_only_with_all_unreviewed() -> None:
    cards, repo = setup(2)
    Pipeline(repo, FakeExtractor(), known_names(cards), version="v1").run(
        plan(cards, repo.stored(), version="v1")
    )
    assert plan(cards, repo.stored(), version="v2").llm == ()
    assert len(plan(cards, repo.stored(), mode="all-unreviewed", version="v2").llm) == 2


def test_rate_limit_stops_and_resumes() -> None:
    cards, repo = setup(6)
    ex = FakeExtractor(["success", "rate_limited"])
    result = Pipeline(repo, ex, known_names(cards), version="v1").run(
        plan(cards, repo.stored(), version="v1"), batch_size=2, concurrency=1
    )
    assert result.stopped and result.stop_reason == "rate_limited"
    assert ex.batches == [[1, 2], [3, 4]]
    assert sorted(repo.stored()) == [1, 2]
    again = plan(cards, repo.stored(), version="v1")
    assert [i.card.cid for i in again.llm] == [3, 4, 5, 6]


def test_estimate_uses_measurements() -> None:
    assert estimate(0, 5, 2, []).calls == 0
    guess = estimate(12, 5, 2, [])
    assert (guess.calls, guess.measured, guess.seconds) == (3, False, 120.0)
    recent = [CallRecord("r", "m", (1,), "success", duration_ms=30_000, cost_usd_equiv=0.2)]
    measured = estimate(12, 5, 2, recent)
    assert measured.measured and measured.seconds == 60.0
    assert measured.cost_usd_equiv is not None and abs(measured.cost_usd_equiv - 0.6) < 1e-9


class FlakyRepo(InMemoryIRRepository):
    """Fails to store one card, like a database constraint violation would."""

    def save_ir(self, ir: Any, **kwargs: Any) -> None:
        if ir.cid == 2:
            raise RepositoryError("保存に失敗しました (cid=2)")
        super().save_ir(ir, **kwargs)


def test_a_card_that_cannot_be_saved_does_not_stop_the_run() -> None:
    cards = [card(i) for i in range(1, 4)]
    repo = FlakyRepo(cards)
    result = Pipeline(repo, FakeExtractor(), known_names(cards), version="v1").run(
        plan(cards, repo.stored(), version="v1"), batch_size=3
    )
    assert (result.extracted, result.failed) == (2, 1)
    assert repo.stored()[2].status == "failed"
    assert "save_error" in (repo.stored()[2].error or "")
