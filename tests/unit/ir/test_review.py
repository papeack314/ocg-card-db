import json
from pathlib import Path

import pytest

from ocg_card_db.ir.model import CardEffectIR
from ocg_card_db.ir.pipeline import Pipeline, known_names, plan
from ocg_card_db.ir.repository import CardRecord, InMemoryIRRepository
from ocg_card_db.ir.review import ReviewError, export, import_file
from tests.unit.ir.test_pipeline import FakeExtractor

TEXT = "①：発動できる。カードを１枚ドローする。"


def setup() -> tuple[CardRecord, InMemoryIRRepository]:
    card = CardRecord(1, "架空1", TEXT, None, "a" * 64, "monster", frozenset({"効果"}))
    repo = InMemoryIRRepository([card])
    repo.save_ir(
        CardEffectIR.model_validate(
            {
                "cid": 1,
                "source_hash": "a" * 64,
                "effects": [{"label": "1", "kind": "ignition", "span": {"start": 0, "end": 5}}],
            }
        ),
        status="needs_review",
        extractor_version="v",
        model="m",
        review_reasons=["low_coverage: 0.5"],
    )
    return card, repo


def test_export_contains_no_card_text(tmp_path: Path) -> None:
    card, repo = setup()
    ((_, row, path),) = export(repo, [card], tmp_path)
    assert row is not None and row.status == "needs_review"
    content = path.read_text(encoding="utf-8")
    assert "発動できる" not in content
    assert json.loads(content)["effects"][0]["span"] == {"source": "text", "start": 0, "end": 5}


def test_import_marks_reviewed_and_survives_reextraction(tmp_path: Path) -> None:
    card, repo = setup()
    ((_, _, path),) = export(repo, [card], tmp_path / "out")
    data = json.loads(path.read_text(encoding="utf-8"))
    data["effects"][0]["actions"] = [{"verb": "draw", "amount": 1}]
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    gold = tmp_path / "gold"
    import_file(repo, path, gold_dir=gold)
    assert repo.stored()[1].status == "reviewed"
    assert (gold / "1.json").exists()
    work = plan([card], repo.stored(), mode="all-unreviewed", version="other")
    assert work.unchanged == (1,)
    changed = CardRecord(1, "架空1", TEXT, None, "b" * 64, "monster", frozenset({"効果"}))
    work = plan([changed], repo.stored(), version="other")
    Pipeline(repo, FakeExtractor(), known_names([changed]), version="other").run(work)
    assert repo.stored()[1].status in ("extracted", "needs_review")


def test_import_rejects_text_and_stale_hash(tmp_path: Path) -> None:
    _, repo = setup()
    path = tmp_path / "1.json"
    data = {"cid": 1, "source_hash": "a" * 64, "effects": [
        {"label": "1", "kind": "ignition", "span": {"quote": "発動できる"}}]}  # fmt: skip
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ReviewError, match=r"span\.quote"):
        import_file(repo, path)
    data = {"cid": 1, "source_hash": "c" * 64}
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ReviewError, match="変わっています"):
        import_file(repo, path)
    path.write_text(json.dumps({"cid": 9, "source_hash": "a" * 64}), encoding="utf-8")
    with pytest.raises(ReviewError, match="ない"):
        import_file(repo, path)
