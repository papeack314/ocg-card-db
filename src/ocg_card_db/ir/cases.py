"""Evaluation cases (evals/effect_ir/cases.yaml, contracts/query-api.md, FR-032)."""

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ocg_card_db.ir.query import IRIndex, MatchHit, PartRef, QueryError, RoleQuery
from ocg_card_db.ir.repository import IRRepository


class _C(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class PartSpec(_C):
    card: str
    effect: str
    part: str = "event"


class Expected(_C):
    card: str
    effect: str | None = None


class Step(_C):
    from_: PartSpec = Field(alias="from")
    direction: Literal["consumers", "producers", "simultaneous", "responders"]
    expect_includes: list[Expected]


class Case(_C):
    id: str
    description: str = ""
    type: Literal["search", "match", "match_chain", "simultaneous"]
    query: RoleQuery | None = None
    expect_includes: list[str | Expected] = Field(default_factory=list)
    from_: PartSpec | None = Field(default=None, alias="from")
    direction: Literal["consumers", "producers", "simultaneous", "responders"] | None = None
    steps: list[Step] = Field(default_factory=list)


class CaseError(Exception):
    """The case file is invalid."""


def load_cases(path: Path) -> list[Case]:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or []
        return [Case.model_validate(item) for item in data]
    except (OSError, yaml.YAMLError, ValidationError) as exc:
        raise CaseError(f"評価ケースの形式が正しくありません: {path}: {exc}") from exc


def _expected(items: list[str | Expected]) -> list[Expected]:
    return [Expected(card=i) if isinstance(i, str) else i for i in items]


def _missing(hits: list[tuple[str, str | None]], expected: list[Expected]) -> list[str]:
    found = set(hits)
    names = {name for name, _ in hits}
    missing = []
    for e in expected:
        ok = (e.card, e.effect) in found if e.effect else e.card in names
        if not ok:
            missing.append(f"{e.card}{'[' + e.effect + ']' if e.effect else ''}")
    return missing


def _ref(index: IRIndex, spec: PartSpec) -> PartRef:
    cid = next((c.cid for c in index.cards.values() if c.name == spec.card), None)
    if cid is None:
        raise QueryError(f"効果表現がありません: {spec.card}")
    return PartRef(cid, spec.effect, spec.part)


def _match(index: IRIndex, spec: PartSpec, direction: str) -> list[MatchHit]:
    ref = _ref(index, spec)
    if direction == "consumers":
        return index.consumers_of(ref)
    if direction == "producers":
        return index.producers_for(ref)
    if direction == "responders":
        return index.responders_to(ref)
    return index.simultaneous_with(ref)


def run_case(case: Case, index: IRIndex) -> dict[str, Any]:
    try:
        if case.type == "search":
            if case.query is None:
                raise CaseError("query がありません")
            hits = [(h.card_name, h.effect_label) for h in index.search(case.query)]
            missing = _missing(hits, _expected(case.expect_includes))
        elif case.type in ("match", "simultaneous"):
            if case.from_ is None:
                raise CaseError("from がありません")
            direction = case.direction or (
                "simultaneous" if case.type == "simultaneous" else "consumers"
            )
            hits = [(h.card_name, h.effect_label) for h in _match(index, case.from_, direction)]
            missing = _missing(hits, _expected(case.expect_includes))
        else:
            missing = []
            for n, step in enumerate(case.steps, start=1):
                hits = [
                    (h.card_name, h.effect_label) for h in _match(index, step.from_, step.direction)
                ]
                missing += [f"step{n}: {m}" for m in _missing(hits, step.expect_includes)]
    except (QueryError, CaseError) as exc:
        return {"id": case.id, "passed": False, "detail": str(exc)}
    return {
        "id": case.id,
        "passed": not missing,
        "detail": "見つからない: " + ", ".join(missing) if missing else "",
    }


def run_cases(cases: list[Case], repo: IRRepository) -> list[dict[str, Any]]:
    index = IRIndex.load(repo)
    return [run_case(case, index) for case in cases]
