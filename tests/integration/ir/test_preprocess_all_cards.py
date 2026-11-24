"""Run the rule-based preprocessing over every card in the application database (read only)."""

import os
import re
from collections import Counter
from collections.abc import Iterator

import psycopg
import pytest
from dotenv import find_dotenv, load_dotenv

from ocg_card_db.ir.preprocess import CardInput, normalize, preprocess

pytestmark = pytest.mark.integration

_EFFECT_MARK = re.compile(r"(?:^|(?<=。))[①-⑳]：", re.MULTILINE)

CARDS_SQL = """
SELECT c.cid, c.name, c.text, m.pendulum_text, c.card_type_id,
       coalesce(array_agg(mt.name) FILTER (WHERE mt.name IS NOT NULL), '{}')
FROM cards c
LEFT JOIN monsters m USING (cid)
LEFT JOIN card_monster_types cmt USING (cid)
LEFT JOIN monster_types mt ON mt.id = cmt.monster_type_id
GROUP BY c.cid, m.pendulum_text
"""


def load_cards() -> Iterator[CardInput]:
    load_dotenv(find_dotenv(usecwd=True), override=False)
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.skip("DATABASE_URL is not set")
    with psycopg.connect(url) as conn:
        rows = conn.execute(CARDS_SQL).fetchall()
    if not rows:
        pytest.skip("no cards fetched yet")
    for cid, name, text, ptext, card_type, types in rows:
        yield CardInput(
            cid=int(cid),
            name=str(name),
            text=str(text or ""),
            pendulum_text=str(ptext) if ptext else None,
            monster_types=frozenset(str(t) for t in types),
            is_monster=int(card_type) == 1,
        )


def test_preprocess_every_card() -> None:
    problems: Counter[str] = Counter()
    examples: dict[str, str] = {}
    total = 0
    for card in load_cards():
        total += 1
        pre = preprocess(card)
        expected = len(_EFFECT_MARK.findall(normalize(card.text))) + len(
            _EFFECT_MARK.findall(normalize(card.pendulum_text))
        )
        numbered = sum(1 for seg in pre.segments if not seg.label.endswith("0"))
        if numbered != expected:
            problems["segment_count"] += 1
            examples.setdefault("segment_count", card.name)
        for seg in pre.segments:
            if pre.slice(seg.range).strip() == "":
                problems["empty_segment"] += 1
                examples.setdefault("empty_segment", card.name)
        no_materials = card.text.startswith(("このカード", "ルール上"))
        if (
            card.monster_types & {"融合", "シンクロ", "エクシーズ", "リンク"}
            and not pre.material_line
            and not no_materials
        ):
            problems["missing_material_line"] += 1
            examples.setdefault("missing_material_line", card.name)
    assert total > 0
    assert problems["segment_count"] == 0, examples
    assert problems["empty_segment"] == 0, examples
    assert problems["missing_material_line"] == 0, examples
