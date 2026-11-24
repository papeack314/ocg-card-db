"""Run evals/effect_ir/cases.yaml against the application database (read only).

Covers the US3/US4 acceptance scenarios (tasks T042, T046). Skips until the pilot set has
been extracted; reports every failing case at once.
"""

import os
from pathlib import Path

import psycopg
import pytest
from dotenv import find_dotenv, load_dotenv

from ocg_card_db.ir.cases import load_cases, run_cases
from ocg_card_db.ir.pilot import load_pilot, resolve
from ocg_card_db.ir.repository import PostgresIRRepository

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[3]
CASES = ROOT / "evals" / "effect_ir" / "cases.yaml"
PILOT = ROOT / "pilot" / "pilot_set.yaml"


def test_cases_pass_on_extracted_pilot() -> None:
    load_dotenv(find_dotenv(usecwd=True), override=False)
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.skip("DATABASE_URL is not set")
    with psycopg.connect(url, autocommit=True) as conn:
        exists = conn.execute("SELECT to_regclass('card_effect_irs')").fetchone()
        if exists is None or exists[0] is None:
            pytest.skip("effect IR tables do not exist yet")
        repo = PostgresIRRepository(conn)
        cids = resolve(load_pilot(PILOT), repo.load_cards()).cids
        missing = set(cids) - set(repo.stored(list(cids)))
        if missing:
            pytest.skip(f"pilot set is not fully extracted yet ({len(missing)} cards left)")
        results = run_cases(load_cases(CASES), repo)
    failed = [r for r in results if not r["passed"]]
    assert not failed, failed
