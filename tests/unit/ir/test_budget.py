"""Re-extraction of affected cards (FR-053) and budgeted runs (FR-055, FR-056)."""

import dataclasses
from collections.abc import Sequence

from ocg_card_db.ir.extractor import BatchItem, ExtractResult
from ocg_card_db.ir.pipeline import Pipeline, known_names, plan, run_budgeted
from ocg_card_db.ir.repository import RunRound
from tests.unit.ir.test_pipeline import FakeExtractor, setup


class CostlyExtractor(FakeExtractor):
    """Every call costs ``cost``; ``outcomes`` as in FakeExtractor."""

    def __init__(self, outcomes: Sequence[str] = (), cost: float = 0.5) -> None:
        super().__init__(outcomes)
        self.cost = cost

    def extract(self, batch: Sequence[BatchItem]) -> ExtractResult:
        return dataclasses.replace(super().extract(batch), cost_usd_equiv=self.cost)


def test_patterns_mode_reextracts_only_affected_cards() -> None:
    cards, repo = setup(4)
    Pipeline(repo, FakeExtractor(), known_names(cards), version="v1").run(
        plan(cards, repo.stored(), version="v1")
    )
    repo.save_card_patterns({1: {"pay_lp": 1}, 2: {"draw": 1}, 3: {"pay_lp": 2}}, catalog_version=5)
    affected = repo.cards_with_patterns(["pay_lp"])
    assert affected == {1, 3}
    work = plan(cards, repo.stored(), mode="patterns", version="v2", affected=affected)
    assert [i.card.cid for i in work.llm] == [1, 3]
    assert set(work.unchanged) == {2, 4}  # a newer version alone does not re-extract them


def test_patterns_mode_keeps_reviewed_cards() -> None:
    cards, repo = setup(2)
    Pipeline(repo, FakeExtractor(), known_names(cards), version="v1").run(
        plan(cards, repo.stored(), version="v1")
    )
    for row in repo.stored().values():
        assert row.ir is not None
        repo.save_ir(row.ir, status="reviewed", extractor_version="v1", model="m")
    work = plan(cards, repo.stored(), mode="patterns", version="v2", affected={1, 2})
    assert work.llm == ()


def test_budget_limits_the_number_of_calls() -> None:
    cards, repo = setup(12)
    ex = CostlyExtractor(cost=0.5)
    pipe = Pipeline(repo, ex, known_names(cards), version="v1")
    reports: list[RunRound] = []
    result = run_budgeted(
        pipe,
        lambda: plan(cards, repo.stored(), version="v1"),
        budget=1.6,
        cost_per_call=0.5,
        batch_size=2,
        concurrency=1,
        round_calls=2,
        report=reports.append,
    )
    # 1.6 allows 3 calls of 0.5: a round of 2 calls, then a round of 1 call, then stop.
    assert len(ex.batches) == 3
    assert result.stop_reason == "budget"
    assert [r.calls for r in result.rounds] == [2, 1]
    assert result.rounds[-1].total_cost_usd_equiv == 1.5
    assert result.remaining == 6
    assert repo.extraction_runs[result.run_id]["finished"] is True
    assert reports == result.rounds


def test_usage_limit_waits_and_resumes_without_repeating_cards() -> None:
    cards, repo = setup(6)
    ex = CostlyExtractor(["success", "rate_limited"], cost=0.1)
    pipe = Pipeline(repo, ex, known_names(cards), version="v1")
    waited: list[float] = []
    result = run_budgeted(
        pipe,
        lambda: plan(cards, repo.stored(), version="v1"),
        budget=10.0,
        cost_per_call=0.1,
        batch_size=2,
        concurrency=1,
        round_calls=5,
        wait_seconds=60,
        sleep=waited.append,
    )
    assert waited == [60]
    assert result.stop_reason is None and result.remaining == 0
    done = [cid for batch in ex.batches[2:] for cid in batch]
    assert sorted(done) == [3, 4, 5, 6]  # cards 1-2 were not extracted again
    assert result.rounds[0].note == "rate_limited"


def test_waits_are_bounded() -> None:
    cards, repo = setup(2)
    ex = CostlyExtractor(["rate_limited"] * 5, cost=0.0)
    pipe = Pipeline(repo, ex, known_names(cards), version="v1")
    result = run_budgeted(
        pipe,
        lambda: plan(cards, repo.stored(), version="v1"),
        budget=1.0,
        cost_per_call=0.1,
        max_waits=2,
        sleep=lambda _s: None,
    )
    assert result.stop_reason == "waits_exhausted"
    assert result.remaining == 2


def test_budgeted_patterns_run_does_not_repeat_cards() -> None:
    # Regression (2026-11-28): the patterns mode planned the same affected cards after every
    # round, so a budgeted run extracted the first cards again and again.
    cards, repo = setup(6)
    Pipeline(repo, FakeExtractor(), known_names(cards), version="v1").run(
        plan(cards, repo.stored(), version="v1")
    )
    ex = CostlyExtractor(cost=0.1)
    pipe = Pipeline(repo, ex, known_names(cards), version="v2")
    affected = {1, 2, 3, 4}
    result = run_budgeted(
        pipe,
        lambda: plan(cards, repo.stored(), mode="patterns", version="v2", affected=affected),
        budget=10.0,
        cost_per_call=0.1,
        batch_size=1,
        concurrency=1,
        round_calls=2,
    )
    done = [cid for batch in ex.batches for cid in batch]
    assert sorted(done) == [1, 2, 3, 4]
    assert result.stop_reason is None and result.remaining == 0
