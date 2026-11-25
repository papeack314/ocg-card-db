"""Language-model extraction through Claude Code's non-interactive mode (research R2)."""

import json
import subprocess
import tempfile
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any, Protocol

from pydantic import ValidationError

from ocg_card_db.ir.model import CardBody, ExtractionOutput, json_schema
from ocg_card_db.ir.preprocess import Preprocessed, face_up_once_labels
from ocg_card_db.ir.repository import CallOutcome, CardRecord

DEFAULT_TIMEOUT = 600.0


@dataclass(frozen=True, slots=True)
class BatchItem:
    card: CardRecord
    pre: Preprocessed


@dataclass(frozen=True, slots=True)
class ExtractResult:
    outcome: CallOutcome
    bodies: dict[int, CardBody] = field(default_factory=dict)
    error: str | None = None
    duration_ms: int | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cache_read_tokens: int | None = None
    cost_usd_equiv: float | None = None

    @property
    def should_stop(self) -> bool:
        return self.outcome in ("rate_limited", "overloaded")


class Extractor(Protocol):
    model: str

    def extract(self, batch: Sequence[BatchItem]) -> ExtractResult: ...


@dataclass(frozen=True, slots=True)
class Completed:
    returncode: int
    stdout: str
    stderr: str


Runner = Callable[[list[str], str, float, Path], Completed]


def run_subprocess(cmd: list[str], stdin: str, timeout: float, cwd: Path) -> Completed:
    proc = subprocess.run(
        cmd, input=stdin, capture_output=True, text=True, timeout=timeout, cwd=cwd, check=False
    )
    return Completed(proc.returncode, proc.stdout, proc.stderr)


def load_template() -> str:
    return resources.files("ocg_card_db.ir").joinpath("prompts/extract.md").read_text("utf-8")


def system_prompt(examples: Sequence[str] = ()) -> str:
    block = ""
    if examples:
        block = "\n## Examples\n\n" + "\n\n".join(examples) + "\n"
    return load_template().replace("{examples}", block)


def _type_line(card: CardRecord) -> str:
    if card.card_type != "monster":
        kind = "魔法" if card.card_type == "spell" else "罠"
        return f"{kind} / {card.spell_trap_type or ''}"
    stats = []
    for label, value in (("レベル", card.level), ("ランク", card.rank), ("リンク", card.link)):
        if value is not None:
            stats.append(f"{label}{value}")
    types = "・".join(sorted(card.monster_types))
    return f"モンスター / {card.attribute} / {card.race} / {' '.join(stats)} / {types}"


def describe(item: BatchItem) -> str:
    """Render one card for the user prompt."""
    pre, card = item.pre, item.card
    lines = [f"### cid {card.cid}: {card.name}", f"type: {_type_line(card)}"]
    if pre.material_line:
        lines.append(f"material line: {pre.slice(pre.material_line)}")
    for rng in pre.summon_lines:
        lines.append(f"summon condition: {pre.slice(rng)}")
    if pre.summon_limit is not None:
        lines.append(f"summon limit (once_per_turn): {pre.slice(pre.summon_limit)}")
    for rng in pre.permit_lines:
        lines.append(f"activation permit: {pre.slice(rng)}")
    for clause in pre.frequencies:
        labels = ",".join(clause.labels) or "all"
        lines.append(
            f"frequency: scope={clause.scope} labels={labels} count={clause.count}"
            f" shared={clause.shared} target={clause.target}"
        )
    for label in face_up_once_labels(pre):
        lines.append(
            f"frequency: scope=while_face_up_once labels={label} (in addition to the above)"
        )
    for alias in pre.aliases:
        lines.append(f"name alias: {alias.name} ({alias.zones_phrase or 'rule'})")
    for ref in pre.treated_as_archetypes:
        lines.append(f"treated as archetype: {ref.name}")
    lines.append("text:")
    lines.append(pre.text)
    if pre.pendulum_text:
        lines.append("pendulum text:")
        lines.append(pre.pendulum_text)
    lines.append("segments:")
    for seg in pre.segments:
        lines.append(f"[{seg.label}] {pre.slice(seg.range)}")
    if not pre.segments:
        lines.append("(no effects)")
    return "\n".join(lines)


def user_prompt(batch: Sequence[BatchItem]) -> str:
    cards = "\n\n".join(describe(item) for item in batch)
    cids = ", ".join(str(item.card.cid) for item in batch)
    return f"Convert these {len(batch)} cards (cids: {cids}).\n\n{cards}\n"


_RATE_LIMIT_HINTS = ("rate limit", "usage limit", "limit reached", "rate_limit", "429")
_OVERLOAD_HINTS = ("overloaded", "529", "capacity")


def classify_failure(payload: dict[str, Any] | None, stderr: str) -> CallOutcome:
    status = payload.get("api_error_status") if payload else None
    text = (json.dumps(payload, ensure_ascii=False) if payload else "") + " " + stderr
    lowered = text.lower()
    if status == 429 or any(h in lowered for h in _RATE_LIMIT_HINTS):
        return "rate_limited"
    if status in (529, 503) or any(h in lowered for h in _OVERLOAD_HINTS):
        return "overloaded"
    return "error"


def _int(value: Any) -> int | None:
    return int(value) if isinstance(value, (int, float)) else None


class ClaudeCliExtractor:
    """Calls ``claude -p`` with a JSON Schema and parses its structured output."""

    def __init__(
        self,
        model: str,
        *,
        examples: Sequence[str] = (),
        runner: Runner = run_subprocess,
        executable: str = "claude",
        timeout: float = DEFAULT_TIMEOUT,
    ) -> None:
        self.model = model
        self._examples = tuple(examples)
        self._runner = runner
        self._executable = executable
        self._timeout = timeout
        self._schema = json.dumps(json_schema(), ensure_ascii=False)

    def command(self) -> list[str]:
        return [
            self._executable,
            "-p",
            "--output-format",
            "json",
            "--json-schema",
            self._schema,
            "--tools",
            "",
            "--safe-mode",
            "--system-prompt",
            system_prompt(self._examples),
            "--no-session-persistence",
            "--model",
            self.model,
        ]

    def extract(self, batch: Sequence[BatchItem]) -> ExtractResult:
        started = time.monotonic()
        try:
            with tempfile.TemporaryDirectory(prefix="ocg-ir-") as tmp:
                done = self._runner(self.command(), user_prompt(batch), self._timeout, Path(tmp))
        except subprocess.TimeoutExpired:
            return ExtractResult("error", error="timeout")
        except OSError as exc:
            return ExtractResult("error", error=f"claude を実行できません: {exc}")
        elapsed = int((time.monotonic() - started) * 1000)
        return self.parse(done, batch, elapsed)

    def parse(self, done: Completed, batch: Sequence[BatchItem], elapsed_ms: int) -> ExtractResult:
        try:
            payload = json.loads(done.stdout) if done.stdout.strip() else None
        except json.JSONDecodeError:
            payload = None
        if not isinstance(payload, dict):
            payload = None
        usage = (payload or {}).get("usage") or {}
        meta: dict[str, Any] = {
            "duration_ms": _int((payload or {}).get("duration_ms")) or elapsed_ms,
            "input_tokens": _int(usage.get("input_tokens")),
            "output_tokens": _int(usage.get("output_tokens")),
            "cache_read_tokens": _int(usage.get("cache_read_input_tokens")),
            "cost_usd_equiv": (payload or {}).get("total_cost_usd"),
        }
        failed = (
            payload is None
            or done.returncode != 0
            or payload.get("is_error")
            or payload.get("subtype") != "success"
        )
        if failed:
            outcome = classify_failure(payload, done.stderr)
            detail = (payload or {}).get("result") or done.stderr or done.stdout
            return ExtractResult(outcome, error=str(detail)[:500], **meta)
        assert payload is not None
        structured = payload.get("structured_output")
        if structured is None:
            return ExtractResult("schema_error", error="structured_output がありません", **meta)
        try:
            output = ExtractionOutput.model_validate(structured)
        except (ValidationError, TypeError, ValueError, KeyError) as exc:
            # A malformed answer for one batch must not stop the whole run.
            return ExtractResult("schema_error", error=f"{type(exc).__name__}: {exc}"[:500], **meta)
        wanted = {item.card.cid for item in batch}
        bodies = {body.cid: body for body in output.cards if body.cid in wanted}
        if set(bodies) != wanted or len(output.cards) != len(wanted):
            got = sorted(body.cid for body in output.cards)
            return ExtractResult(
                "cid_mismatch", bodies=bodies, error=f"expected {sorted(wanted)} got {got}", **meta
            )
        return ExtractResult("success", bodies=bodies, **meta)
