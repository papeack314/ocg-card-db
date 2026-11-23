"""data/cards.jsonl を Postgres の正規化テーブルに upsert する。"""

import argparse
import json
import os
from pathlib import Path

import psycopg2
from psycopg2.extras import execute_values

DEFAULT_URL = "postgresql://ocg:ocg@127.0.0.1:5432/ocg_card_db"
SCHEMA = Path(__file__).resolve().parents[2] / "sql" / "schema.sql"


def lookup(cur, table: str) -> dict[str, int]:
    cur.execute(f"SELECT name, id FROM {table}")
    return dict(cur.fetchall())


def upsert(conn, cards: list[dict]) -> None:
    with conn.cursor() as cur:
        cur.execute(SCHEMA.read_text(encoding="utf-8"))
        card_types = lookup(cur, "card_types")
        attributes = lookup(cur, "attributes")
        species = lookup(cur, "species")
        monster_types = lookup(cur, "monster_types")
        st_effects = lookup(cur, "spell_trap_effects")
        directions = lookup(cur, "link_directions")

        # 対応表に無い値(公式の新区分など)は黙って捨てず、KeyError で止める
        card_rows, monster_rows, type_rows, marker_rows = [], [], [], []
        for c in cards:
            cid = c["cid"]
            card_rows.append((
                cid, c["name"], c.get("ruby"), card_types[c["card_type"]],
                c.get("text"),
                st_effects[c["spell_trap_effect"]]
                if "spell_trap_effect" in c else None,
            ))
            if c["card_type"] != "モンスター":
                continue
            monster_rows.append((
                cid, attributes[c["attribute"]], species[c["species"]],
                c["level"], c["rank"], c["link"], c["atk"], c["def"],
                c["atk_raw"], c["def_raw"],
                c["pendulum_scale"], c["pendulum_text"],
            ))
            type_rows += [(cid, monster_types[t]) for t in c["other_items"]]
            marker_rows += [
                (cid, directions[d]) for d in c["link_markers"] or []
            ]

        execute_values(cur, """
            INSERT INTO cards (cid, name, ruby, card_type_id, text,
                               spell_trap_effect_id) VALUES %s
            ON CONFLICT (cid) DO UPDATE SET
                name = EXCLUDED.name, ruby = EXCLUDED.ruby,
                card_type_id = EXCLUDED.card_type_id, text = EXCLUDED.text,
                spell_trap_effect_id = EXCLUDED.spell_trap_effect_id
            """, card_rows)
        execute_values(cur, """
            INSERT INTO monsters (cid, attribute_id, species_id, level, rank,
                link, atk, def, atk_raw, def_raw, pendulum_scale,
                pendulum_text) VALUES %s
            ON CONFLICT (cid) DO UPDATE SET
                attribute_id = EXCLUDED.attribute_id,
                species_id = EXCLUDED.species_id, level = EXCLUDED.level,
                rank = EXCLUDED.rank, link = EXCLUDED.link,
                atk = EXCLUDED.atk, def = EXCLUDED.def,
                atk_raw = EXCLUDED.atk_raw, def_raw = EXCLUDED.def_raw,
                pendulum_scale = EXCLUDED.pendulum_scale,
                pendulum_text = EXCLUDED.pendulum_text
            """, monster_rows)

        # 子テーブルは取り込み対象のカード分を入れ替える
        cids = [c["cid"] for c in cards]
        for table in ("card_monster_types", "card_link_markers"):
            cur.execute(f"DELETE FROM {table} WHERE cid = ANY(%s)", (cids,))
        execute_values(
            cur, "INSERT INTO card_monster_types (cid, monster_type_id) "
                 "VALUES %s", type_rows)
        if marker_rows:
            execute_values(
                cur, "INSERT INTO card_link_markers (cid, direction_id) "
                     "VALUES %s", marker_rows)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jsonl", type=Path, default=Path("data/cards.jsonl"))
    args = ap.parse_args()

    with args.jsonl.open(encoding="utf-8") as f:
        cards = [json.loads(line) for line in f]
    conn = psycopg2.connect(os.environ.get("DATABASE_URL", DEFAULT_URL))
    with conn:  # 1トランザクション
        upsert(conn, cards)
    with conn, conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM cards")
        (total,) = cur.fetchone() or (0,)
        print(f"loaded {len(cards)} rows; cards table now has {total}")
    conn.close()


if __name__ == "__main__":
    main()
