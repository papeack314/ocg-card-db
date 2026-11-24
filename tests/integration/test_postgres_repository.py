"""Integration tests against a real PostgreSQL. Run with: uv run pytest -m integration."""

import dataclasses
import os
from collections.abc import Iterator

import psycopg
import pytest
from dotenv import find_dotenv, load_dotenv
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from ocg_card_db.models import ParsedCard
from ocg_card_db.parser import parse_page
from ocg_card_db.repository import PostgresCardRepository, RepositoryError
from tests.conftest import load_fixture

pytestmark = pytest.mark.integration

TABLES = "card_link_markers, card_monster_types, monsters, cards"


TEST_DB_SUFFIX = "_test"


@pytest.fixture(scope="session")
def test_database_url() -> str:
    """Return a URL for a dedicated test database, never the application database.

    Uses TEST_DATABASE_URL if set. Otherwise derives "<dbname>_test" from DATABASE_URL
    (environment or .env) on the same server and creates it if missing. The tests
    truncate tables, so they must not run against the database holding fetched cards.
    """
    load_dotenv(find_dotenv(usecwd=True), override=False)
    explicit = os.environ.get("TEST_DATABASE_URL")
    if explicit:
        return explicit
    base = os.environ.get("DATABASE_URL")
    if not base:
        pytest.skip("TEST_DATABASE_URL / DATABASE_URL is not set")
    params = conninfo_to_dict(base)
    test_name = f"{params.get('dbname') or 'postgres'}{TEST_DB_SUFFIX}"
    with psycopg.connect(base, autocommit=True) as admin:
        exists = admin.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (test_name,)
        ).fetchone()
        if exists is None:
            admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(test_name)))
    return make_conninfo(base, dbname=test_name)


@pytest.fixture
def repo(test_database_url: str) -> Iterator[PostgresCardRepository]:
    url = test_database_url
    if not str(conninfo_to_dict(url).get("dbname", "")).endswith(TEST_DB_SUFFIX):
        pytest.fail(f"refusing to truncate a non-test database: {url}")
    with psycopg.connect(url, autocommit=True) as conn:
        repository = PostgresCardRepository(conn)
        repository.apply_schema()
        conn.execute(f"TRUNCATE {TABLES} CASCADE")
        yield repository
        conn.execute(f"TRUNCATE {TABLES} CASCADE")


@pytest.fixture(scope="module")
def cards() -> tuple[ParsedCard, ...]:
    return parse_page(load_fixture("list_page.html")).cards


def count(repo: PostgresCardRepository, table: str) -> int:
    row = repo._conn.execute(f"SELECT count(*) FROM {table}").fetchone()
    assert row is not None
    return int(str(row[0]))


def test_schema_is_idempotent(repo: PostgresCardRepository) -> None:
    repo.apply_schema()
    repo.apply_schema()
    assert count(repo, "species") == 26


def test_upsert_and_reupsert(repo: PostgresCardRepository, cards: tuple[ParsedCard, ...]) -> None:
    first = repo.upsert_page(cards)
    assert first.inserted == len(cards)
    sizes = {t: count(repo, t) for t in ("cards", "monsters", "card_monster_types")}
    second = repo.upsert_page(cards)
    assert (second.inserted, second.updated, second.unchanged) == (0, 0, len(cards))
    assert {t: count(repo, t) for t in sizes} == sizes
    assert count(repo, "card_link_markers") == 4


def test_changed_card_replaces_children(
    repo: PostgresCardRepository, cards: tuple[ParsedCard, ...]
) -> None:
    repo.upsert_page(cards)
    pen = next(c for c in cards if c.name == "終天獄神Ωヴィードリウム")
    assert pen.monster is not None
    changed = dataclasses.replace(
        pen, monster=dataclasses.replace(pen.monster, monster_types=("融合", "効果"))
    )
    result = repo.upsert_page([changed])
    assert result.updated == 1
    rows = repo._conn.execute(
        "SELECT count(*) FROM card_monster_types WHERE cid = %s", (pen.cid,)
    ).fetchone()
    assert rows is not None and rows[0] == 2


def test_constraint_violation_rolls_back_whole_page(
    repo: PostgresCardRepository, cards: tuple[ParsedCard, ...]
) -> None:
    monster = next(c for c in cards if c.monster is not None)
    broken = dataclasses.replace(monster, spell_trap_effect="通常")
    with pytest.raises(RepositoryError):
        repo.upsert_page([*cards[:3], broken])
    assert count(repo, "cards") == 0


def test_existing_cids(repo: PostgresCardRepository, cards: tuple[ParsedCard, ...]) -> None:
    repo.upsert_page(cards[:2])
    ids = [c.cid for c in cards[:4]]
    assert repo.existing_cids(ids) == {cards[0].cid, cards[1].cid}
    assert repo.existing_cids([]) == set()
