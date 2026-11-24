"""SC-006: search and matching over the extracted pilot set finish within 5 seconds."""

import os
import time

import psycopg
import pytest
from dotenv import find_dotenv, load_dotenv

from ocg_card_db.ir.query import IRIndex, PartRef, RoleQuery
from ocg_card_db.ir.repository import PostgresIRRepository

pytestmark = pytest.mark.integration

LIMIT_SECONDS = 5.0


def test_search_and_match_are_fast() -> None:
    load_dotenv(find_dotenv(usecwd=True), override=False)
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.skip("DATABASE_URL is not set")
    with psycopg.connect(url, autocommit=True) as conn:
        exists = conn.execute("SELECT to_regclass('card_effect_irs')").fetchone()
        if exists is None or exists[0] is None:
            pytest.skip("effect IR tables do not exist yet")
        started = time.monotonic()
        index = IRIndex.load(PostgresIRRepository(conn))
        if not index.irs:
            pytest.skip("pilot set has not been extracted yet")
        index.search(RoleQuery.model_validate({"effect": {"event": {"event": "special_summoned"}}}))
        cid, ir = next((cid, ir) for cid, ir in index.irs.items() if ir.effects)
        effect = ir.effects[0]
        if effect.costs or effect.actions:
            part = "cost:1" if effect.costs else "action:1"
            index.consumers_of(PartRef(cid, effect.label, part))
        if effect.events:
            index.simultaneous_with(PartRef(cid, effect.label, "event"))
        elapsed = time.monotonic() - started
    assert elapsed < LIMIT_SECONDS, f"{elapsed:.2f}s for {len(index.irs)} cards"
