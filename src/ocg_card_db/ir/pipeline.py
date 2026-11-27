"""The extraction flow: choose targets, preprocess, extract, validate, store (FR-003..FR-008)."""

import hashlib
import json
import time
import uuid
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from typing import Literal

from ocg_card_db.ir.extractor import BatchItem, Extractor, ExtractResult, load_template
from ocg_card_db.ir.model import IR_VERSION, json_schema
from ocg_card_db.ir.preprocess import CardInput, Preprocessed, preprocess
from ocg_card_db.ir.repository import CallRecord, CardRecord, IRRepository, RunRound, StoredIR
from ocg_card_db.ir.validate import KnownNames, finalize, rules_only
from ocg_card_db.repository import RepositoryError

PREPROCESS_VERSION = "4"
DEFAULT_SECONDS_PER_CALL = 60.0

ReextractMode = Literal["changed", "all-unreviewed", "patterns"]


def extractor_version() -> str:
    """Changes whenever the prompt, the output schema or the preprocessing rules change."""
    digest = hashlib.sha256()
    digest.update(load_template().encode("utf-8"))
    digest.update(json.dumps(json_schema(), sort_keys=True).encode("utf-8"))
    digest.update(f"ir{IR_VERSION}-pre{PREPROCESS_VERSION}".encode())
    return digest.hexdigest()[:12]


def to_input(card: CardRecord) -> CardInput:
    return CardInput(
        cid=card.cid,
        name=card.name,
        text=card.text,
        pendulum_text=card.pendulum_text,
        monster_types=card.monster_types,
        is_monster=card.card_type == "monster",
    )


def needs_extraction(
    card: CardRecord,
    stored: StoredIR | None,
    mode: ReextractMode,
    version: str,
    affected: frozenset[int] = frozenset(),
) -> bool:
    """``patterns``: re-extract the cards whose text has a changed expression type (FR-053).

    A card already extracted with the current ``version`` is done, so that a budgeted run,
    which plans again after every round, does not extract the same cards again.
    """
    if stored is None or stored.source_hash != card.content_hash or stored.status == "failed":
        return True
    if stored.status == "reviewed":
        return False
    if mode == "patterns":
        return card.cid in affected and stored.extractor_version != version
    return mode == "all-unreviewed" and stored.extractor_version != version


def normal_summonable(card: CardRecord) -> bool:
    extra = {"融合", "シンクロ", "エクシーズ", "リンク"}
    return card.card_type == "monster" and not (card.monster_types & extra)


@dataclass(frozen=True, slots=True)
class Plan:
    llm: tuple[BatchItem, ...]
    rules_only: tuple[BatchItem, ...]
    unchanged: tuple[int, ...]

    @property
    def total(self) -> int:
        return len(self.llm) + len(self.rules_only) + len(self.unchanged)


def plan(
    cards: Sequence[CardRecord],
    stored: dict[int, StoredIR],
    *,
    mode: ReextractMode = "changed",
    version: str | None = None,
    affected: Iterable[int] = (),
) -> Plan:
    version = version or extractor_version()
    hit = frozenset(affected)
    llm: list[BatchItem] = []
    rules: list[BatchItem] = []
    unchanged: list[int] = []
    for card in cards:
        if not needs_extraction(card, stored.get(card.cid), mode, version, hit):
            unchanged.append(card.cid)
            continue
        item = BatchItem(card, preprocess(to_input(card)))
        (llm if item.pre.has_effects else rules).append(item)
    return Plan(tuple(llm), tuple(rules), tuple(unchanged))


@dataclass(frozen=True, slots=True)
class Estimate:
    calls: int
    seconds: float
    measured: bool
    cost_usd_equiv: float | None


def estimate(
    n_cards: int, batch_size: int, concurrency: int, recent: Sequence[CallRecord]
) -> Estimate:
    calls = -(-n_cards // batch_size) if n_cards else 0
    ok = [c for c in recent if c.outcome == "success" and c.duration_ms]
    if ok:
        per_call = sum(c.duration_ms or 0 for c in ok) / len(ok) / 1000
        costs = [c.cost_usd_equiv for c in ok if c.cost_usd_equiv is not None]
        cost = sum(costs) / len(costs) * calls if costs else None
    else:
        per_call, cost = DEFAULT_SECONDS_PER_CALL, None
    waves = -(-calls // concurrency) if calls else 0
    return Estimate(calls, waves * per_call, bool(ok), cost)


@dataclass
class RunResult:
    run_id: str
    extracted: int = 0
    needs_review: int = 0
    failed: int = 0
    rules_only: int = 0
    unchanged: int = 0
    calls: int = 0
    cost_usd_equiv: float = 0.0
    stopped: bool = False
    stop_reason: str | None = None
    failures: list[tuple[int, str]] = field(default_factory=list)


Progress = Callable[[int, int], None]


def _batches(items: Sequence[BatchItem], size: int) -> list[list[BatchItem]]:
    return [list(items[i : i + size]) for i in range(0, len(items), size)]


class Pipeline:
    def __init__(
        self,
        repo: IRRepository,
        extractor: Extractor,
        known: KnownNames,
        *,
        version: str | None = None,
    ) -> None:
        self.repo = repo
        self.extractor = extractor
        self.known = known
        self.version = version or extractor_version()

    def _store_rules_only(self, item: BatchItem, result: RunResult) -> None:
        ir = rules_only(
            item.card.cid,
            item.pre,
            item.card.content_hash,
            normal_summonable=normal_summonable(item.card),
        )
        self.repo.save_ir(ir, status="extracted", extractor_version=self.version, model=None)
        result.rules_only += 1

    def _store(self, batch: list[BatchItem], res: ExtractResult, result: RunResult) -> None:
        result.calls += 1
        result.cost_usd_equiv += res.cost_usd_equiv or 0.0
        self.repo.add_call(
            CallRecord(
                run_id=result.run_id,
                model=self.extractor.model,
                cids=tuple(i.card.cid for i in batch),
                outcome=res.outcome,
                duration_ms=res.duration_ms,
                input_tokens=res.input_tokens,
                output_tokens=res.output_tokens,
                cache_read_tokens=res.cache_read_tokens,
                cost_usd_equiv=res.cost_usd_equiv,
                error=res.error,
            )
        )
        if res.should_stop:
            # Leave these cards untouched so a rerun picks them up again.
            result.stopped = True
            result.stop_reason = res.outcome
            return
        for item in batch:
            body = res.bodies.get(item.card.cid)
            if body is None:
                error = f"{res.outcome}: {res.error or 'no output for this card'}"
                self.repo.save_failure(
                    item.card.cid,
                    item.card.content_hash,
                    extractor_version=self.version,
                    model=self.extractor.model,
                    error=error,
                )
                result.failed += 1
                result.failures.append((item.card.cid, error))
                continue
            done = finalize(body, item.pre, item.card.content_hash, self.known)
            try:
                self.repo.save_ir(
                    done.ir,
                    status="needs_review" if done.reasons else "extracted",
                    extractor_version=self.version,
                    model=self.extractor.model,
                    review_reasons=done.reasons,
                )
            except RepositoryError as exc:
                # One card that cannot be stored must not stop the whole run.
                error = f"save_error: {exc}"
                self.repo.save_failure(
                    item.card.cid,
                    item.card.content_hash,
                    extractor_version=self.version,
                    model=self.extractor.model,
                    error=error,
                )
                result.failed += 1
                result.failures.append((item.card.cid, error))
                continue
            if done.reasons:
                result.needs_review += 1
            else:
                result.extracted += 1

    def run(
        self,
        work: Plan,
        *,
        batch_size: int = 5,
        concurrency: int = 2,
        progress: Progress | None = None,
    ) -> RunResult:
        result = RunResult(run_id=uuid.uuid4().hex[:12], unchanged=len(work.unchanged))
        total = len(work.llm) + len(work.rules_only)
        done = 0

        def tick(n: int) -> None:
            nonlocal done
            done += n
            if progress:
                progress(done, total)

        for item in work.rules_only:
            self._store_rules_only(item, result)
            tick(1)

        pending_batches = _batches(work.llm, batch_size)
        running: dict[Future[ExtractResult], list[BatchItem]] = {}
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            while pending_batches or running:
                while pending_batches and len(running) < concurrency and not result.stopped:
                    batch = pending_batches.pop(0)
                    running[pool.submit(self.extractor.extract, batch)] = batch
                if not running:
                    break
                finished, _ = wait(running, return_when=FIRST_COMPLETED)
                for future in finished:
                    batch = running.pop(future)
                    self._store(batch, future.result(), result)
                    tick(len(batch))
                if result.stopped:
                    pending_batches.clear()
        return result


# ---------------------------------------------------------------- budgeted runs (FR-055, FR-056)

STOP_ON_LIMIT = ("rate_limited", "overloaded")


@dataclass
class BudgetedResult:
    run_id: str
    rounds: list[RunRound] = field(default_factory=list)
    total_cost: float = 0.0
    stop_reason: str | None = None
    """None when every planned card was handled; budget, waits_exhausted, or an error outcome."""
    remaining: int = 0


def run_budgeted(
    pipeline: Pipeline,
    replan: Callable[[], Plan],
    *,
    budget: float,
    cost_per_call: float,
    batch_size: int = 5,
    concurrency: int = 2,
    round_calls: int = 10,
    wait_seconds: float = 1800.0,
    max_waits: int = 16,
    sleep: Callable[[float], None] = time.sleep,
    report: Callable[[RunRound], None] = lambda _r: None,
) -> BudgetedResult:
    """Extract in rounds within ``budget`` (cost equivalent), resuming after usage limits.

    Before each round the remaining budget is checked against ``cost_per_call`` (the average of
    recent calls); a round is cut short so that its estimate fits. When a round stops on a usage
    limit or overload, wait ``wait_seconds`` and plan again from what is stored, so finished
    cards are not extracted twice. Every round is reported and recorded.
    """
    run_id = uuid.uuid4().hex[:12]
    out = BudgetedResult(run_id)
    waits = 0
    while True:
        work = replan()
        if not (work.llm or work.rules_only):
            break
        allowed = int((budget - out.total_cost) // cost_per_call) if cost_per_call > 0 else 10**9
        calls = min(round_calls, allowed)
        if calls <= 0 and work.llm:
            out.stop_reason = "budget"
            break
        chunk = Plan(work.llm[: max(calls, 0) * batch_size], work.rules_only, ())
        result = pipeline.run(chunk, batch_size=batch_size, concurrency=concurrency)
        out.total_cost += result.cost_usd_equiv
        handled = result.extracted + result.needs_review + result.failed + result.rules_only
        rnd = RunRound(
            len(out.rounds) + 1,
            handled,
            result.extracted,
            result.needs_review,
            result.failed,
            result.calls,
            round(result.cost_usd_equiv, 4),
            round(out.total_cost, 4),
            result.stop_reason or "",
        )
        out.rounds.append(rnd)
        report(rnd)
        pipeline.repo.save_extraction_run(
            run_id, budget=budget, rounds=out.rounds, stop_reason=None, finished=False
        )
        if result.stopped:
            if result.stop_reason not in STOP_ON_LIMIT:
                out.stop_reason = result.stop_reason
                break
            if waits >= max_waits:
                out.stop_reason = "waits_exhausted"
                break
            waits += 1
            sleep(wait_seconds)
    left = replan()
    out.remaining = len(left.llm) + len(left.rules_only)
    pipeline.repo.save_extraction_run(
        run_id, budget=budget, rounds=out.rounds, stop_reason=out.stop_reason, finished=True
    )
    return out


def known_names(cards: Iterable[CardRecord]) -> KnownNames:
    cards = list(cards)
    return KnownNames.of([c.name for c in cards], [c.ruby for c in cards if c.ruby])


def preprocess_card(card: CardRecord) -> Preprocessed:
    return preprocess(to_input(card))
