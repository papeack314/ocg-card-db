from pathlib import Path

import pytest

from ocg_card_db.ir.cases import CaseError, load_cases, run_case, run_cases
from tests.unit.ir.scenario import index, repository

CASES = """
- id: search-same-event-family
  type: search
  query:
    card: {filter: {op: monster_type, values: [synchro]}}
    effect: {event: {event: special_summoned, subject: self}}
  expect_includes: [架空騎士, 架空神]
- id: match-revive
  type: match
  from: {card: 架空月の使い, effect: "1", part: "cost:1"}
  direction: consumers
  expect_includes: [{card: 架空蘇生, effect: "1"}]
- id: chain-equip-loop
  type: match_chain
  steps:
    - from: {card: 架空竜王, effect: "3", part: "cost:1"}
      direction: consumers
      expect_includes: [{card: 架空竜騎士, effect: "2"}]
    - from: {card: 架空竜騎士, effect: "2", part: "action:1"}
      direction: consumers
      expect_includes: [{card: 架空竜王, effect: "2"}]
- id: simultaneous-synchro
  type: simultaneous
  from: {card: 架空精, effect: "3"}
  expect_includes: [架空騎士, 架空神]
- id: fails-on-purpose
  type: search
  query: {effect: {kind: [rule]}}
  expect_includes: [存在しない札]
- id: unknown-card
  type: match
  from: {card: 未抽出の札, effect: "1"}
  expect_includes: []
"""


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "cases.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_cases_pass_and_fail(tmp_path: Path) -> None:
    results = {r["id"]: r for r in run_cases(load_cases(write(tmp_path, CASES)), repository())}
    for case_id in (
        "search-same-event-family",
        "match-revive",
        "chain-equip-loop",
        "simultaneous-synchro",
    ):
        assert results[case_id]["passed"], results[case_id]
    assert not results["fails-on-purpose"]["passed"]
    assert "存在しない札" in results["fails-on-purpose"]["detail"]
    assert not results["unknown-card"]["passed"]


def test_invalid_case_file(tmp_path: Path) -> None:
    with pytest.raises(CaseError):
        load_cases(write(tmp_path, "- {id: x, type: search, bogus: 1}\n"))


def test_search_without_query_fails_cleanly(tmp_path: Path) -> None:
    (case,) = load_cases(write(tmp_path, "- {id: x, type: search}\n"))
    assert run_case(case, index())["passed"] is False


def test_expect_within_checks_the_rank(tmp_path: Path) -> None:
    template = """
- id: ranked
  type: simultaneous
  from: {card: 架空精, effect: "3"}
  context: [架空精, 架空月の使い]
  expect_within: WITHIN
  expect_includes: [架空騎士, 架空神]
"""
    idx = index()
    path = tmp_path / "cases.yaml"
    path.write_text(template.replace("WITHIN", "2"), encoding="utf-8")
    assert run_case(load_cases(path)[0], idx)["passed"]
    # Two expected cards cannot both be first.
    path.write_text(template.replace("WITHIN", "1"), encoding="utf-8")
    result = run_case(load_cases(path)[0], idx)
    assert not result["passed"]
    assert "が 2 位 (1 位以内の期待)" in result["detail"]
