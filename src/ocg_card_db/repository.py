"""Persistence of parsed cards into PostgreSQL."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from importlib import resources
from typing import Protocol

import psycopg

from ocg_card_db import masters
from ocg_card_db.models import ParsedCard, content_hash


class RepositoryError(Exception):
    """A database operation failed."""


@dataclass(frozen=True, slots=True)
class UpsertCounts:
    inserted: int = 0
    updated: int = 0
    unchanged: int = 0


class CardRepository(Protocol):
    def apply_schema(self) -> None: ...

    def existing_cids(self, cids: Iterable[int]) -> set[int]: ...

    def upsert_page(self, cards: Sequence[ParsedCard]) -> UpsertCounts:
        """Store all cards atomically; nothing is stored if any card fails."""
        ...


def load_schema() -> bytes:
    """Return the bundled schema.sql."""
    return resources.files("ocg_card_db").joinpath("schema.sql").read_bytes()


_UPSERT_CARD = """
INSERT INTO cards (cid, name, ruby, card_type_id, text, spell_trap_effect_id, content_hash)
VALUES (%s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (cid) DO UPDATE SET
    name = EXCLUDED.name,
    ruby = EXCLUDED.ruby,
    card_type_id = EXCLUDED.card_type_id,
    text = EXCLUDED.text,
    spell_trap_effect_id = EXCLUDED.spell_trap_effect_id,
    content_hash = EXCLUDED.content_hash,
    updated_at = now()
"""

_INSERT_MONSTER = """
INSERT INTO monsters (cid, attribute_id, species_id, level, rank, link, atk, def,
                      atk_raw, def_raw, pendulum_scale, pendulum_text)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
"""


class PostgresCardRepository:
    """CardRepository backed by a psycopg connection (expected in autocommit mode)."""

    def __init__(self, conn: psycopg.Connection[tuple[object, ...]]) -> None:
        self._conn = conn

    def apply_schema(self) -> None:
        try:
            with self._conn.transaction():
                self._conn.execute(load_schema())
        except psycopg.Error as exc:
            raise RepositoryError(f"スキーマの適用に失敗しました: {exc}") from exc

    def existing_cids(self, cids: Iterable[int]) -> set[int]:
        ids = list(cids)
        if not ids:
            return set()
        try:
            rows = self._conn.execute("SELECT cid FROM cards WHERE cid = ANY(%s)", (ids,))
            return {int(str(row[0])) for row in rows}
        except psycopg.Error as exc:
            raise RepositoryError(f"既存カードの照会に失敗しました: {exc}") from exc

    def upsert_page(self, cards: Sequence[ParsedCard]) -> UpsertCounts:
        if not cards:
            return UpsertCounts()
        inserted = updated = unchanged = 0
        try:
            with self._conn.transaction(), self._conn.cursor() as cur:
                cur.execute(
                    "SELECT cid, content_hash FROM cards WHERE cid = ANY(%s)",
                    ([c.cid for c in cards],),
                )
                stored = {int(str(cid)): str(h) for cid, h in cur.fetchall()}
                for card in cards:
                    digest = content_hash(card)
                    if card.cid not in stored:
                        inserted += 1
                    elif stored[card.cid] == digest:
                        unchanged += 1
                        continue
                    else:
                        updated += 1
                    self._write_card(cur, card, digest)
        except psycopg.Error as exc:
            raise RepositoryError(f"カードの格納に失敗しました: {exc}") from exc
        return UpsertCounts(inserted=inserted, updated=updated, unchanged=unchanged)

    @staticmethod
    def _write_card(cur: psycopg.Cursor[tuple[object, ...]], card: ParsedCard, digest: str) -> None:
        effect_id = (
            masters.lookup("spell_trap_effects", card.spell_trap_effect)
            if card.spell_trap_effect is not None
            else None
        )
        cur.execute(
            _UPSERT_CARD,
            (
                card.cid,
                card.name,
                card.ruby,
                masters.lookup("card_types", card.card_type),
                card.text,
                effect_id,
                digest,
            ),
        )
        cur.execute("DELETE FROM monsters WHERE cid = %s", (card.cid,))
        cur.execute("DELETE FROM card_monster_types WHERE cid = %s", (card.cid,))
        cur.execute("DELETE FROM card_link_markers WHERE cid = %s", (card.cid,))

        m = card.monster
        if m is None:
            return
        cur.execute(
            _INSERT_MONSTER,
            (
                card.cid,
                masters.lookup("attributes", m.attribute),
                masters.lookup("species", m.species),
                m.level,
                m.rank,
                m.link,
                m.atk,
                m.def_,
                m.atk_raw,
                m.def_raw,
                m.pendulum_scale,
                m.pendulum_text,
            ),
        )
        cur.executemany(
            "INSERT INTO card_monster_types (cid, monster_type_id) VALUES (%s, %s)",
            [(card.cid, masters.lookup("monster_types", t)) for t in m.monster_types],
        )
        cur.executemany(
            "INSERT INTO card_link_markers (cid, direction_id) VALUES (%s, %s)",
            [(card.cid, masters.lookup("link_directions", d)) for d in m.link_markers],
        )
