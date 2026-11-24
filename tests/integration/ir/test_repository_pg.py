"""PostgresIRRepository against a dedicated test database (uv run pytest -m integration)."""

from collections.abc import Iterator

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict

from ocg_card_db.ir.model import CardEffectIR
from ocg_card_db.ir.repository import (
    CallRecord,
    EvalRun,
    PostgresIRRepository,
    ReviewedOverwriteError,
)
from ocg_card_db.parser import parse_page
from ocg_card_db.repository import PostgresCardRepository
from tests.conftest import load_fixture
from tests.integration.test_postgres_repository import TEST_DB_SUFFIX, test_database_url

pytestmark = pytest.mark.integration
__all__ = ["test_database_url"]

IR_TABLES = "ir_extraction_calls, ir_eval_runs, card_effect_irs"


@pytest.fixture
def conn(test_database_url: str) -> Iterator[psycopg.Connection[tuple[object, ...]]]:
    if not str(conninfo_to_dict(test_database_url).get("dbname", "")).endswith(TEST_DB_SUFFIX):
        pytest.fail("refusing to truncate a non-test database")
    with psycopg.connect(test_database_url, autocommit=True) as connection:
        cards = PostgresCardRepository(connection)
        cards.apply_schema()
        PostgresIRRepository(connection).apply_schema()
        connection.execute(f"TRUNCATE {IR_TABLES} CASCADE")
        connection.execute(
            "TRUNCATE card_link_markers, card_monster_types, monsters, cards CASCADE"
        )
        cards.upsert_page(parse_page(load_fixture("list_page.html")).cards)
        yield connection
        connection.execute(f"TRUNCATE {IR_TABLES} CASCADE")


def first_card(repo: PostgresIRRepository) -> tuple[int, str]:
    card = repo.load_cards()[0]
    return card.cid, card.content_hash


def sample_ir(cid: int, source_hash: str, verb: str = "draw") -> CardEffectIR:
    return CardEffectIR.model_validate(
        {
            "cid": cid,
            "source_hash": source_hash,
            "archetypes": [{"name": "架空", "relation": "name_contains"}],
            "effects": [
                {
                    "label": "1",
                    "kind": "ignition",
                    "events": [],
                    "actions": [{"verb": verb, "amount": 1}],
                },
                {"label": "2", "kind": "trigger", "events": [{"event": "sent_to_gy"}]},
            ],
        }
    )


def count(conn: psycopg.Connection[tuple[object, ...]], table: str) -> int:
    row = conn.execute(f"SELECT count(*) FROM {table}").fetchone()
    assert row is not None
    return int(str(row[0]))


def test_schema_is_idempotent(conn: psycopg.Connection[tuple[object, ...]]) -> None:
    repo = PostgresIRRepository(conn)
    repo.apply_schema()
    repo.apply_schema()
    assert count(conn, "ir_event_types") > 20


def test_save_rebuilds_projection(conn: psycopg.Connection[tuple[object, ...]]) -> None:
    repo = PostgresIRRepository(conn)
    cid, h = first_card(repo)
    repo.save_ir(sample_ir(cid, h), status="extracted", extractor_version="v1", model="opus")
    repo.save_ir(
        sample_ir(cid, h, "destroy"), status="extracted", extractor_version="v1", model="opus"
    )
    assert count(conn, "ir_effects") == 2
    assert count(conn, "ir_effect_events") == 1
    row = conn.execute("SELECT verb FROM ir_actions").fetchall()
    assert row == [("destroy",)]
    stored = repo.stored([cid])[cid]
    assert stored.ir == sample_ir(cid, h, "destroy")


def test_reviewed_guard_and_failure(conn: psycopg.Connection[tuple[object, ...]]) -> None:
    repo = PostgresIRRepository(conn)
    cid, h = first_card(repo)
    repo.save_ir(sample_ir(cid, h), status="reviewed", extractor_version="v1", model=None)
    with pytest.raises(ReviewedOverwriteError):
        repo.save_ir(sample_ir(cid, h), status="extracted", extractor_version="v2", model="opus")
    repo.save_failure(cid, "f" * 64, extractor_version="v2", model="opus", error="boom")
    assert repo.stored([cid])[cid].status == "failed"
    assert count(conn, "ir_effects") == 0


def test_calls_and_eval_runs(conn: psycopg.Connection[tuple[object, ...]]) -> None:
    repo = PostgresIRRepository(conn)
    cid, _ = first_card(repo)
    repo.add_call(
        CallRecord("run", "opus", (cid,), "success", duration_ms=1200, cost_usd_equiv=0.1)
    )
    assert repo.recent_calls("opus")[0].duration_ms == 1200
    repo.save_eval_run(EvalRun("v1", "opus", {"effects": 1.0}, []))
    last = repo.last_eval_run()
    assert last is not None and last.metrics == {"effects": 1.0}
