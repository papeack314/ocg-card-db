from typing import Any

import pytest

from ocg_card_db.ir.model import CardBody
from ocg_card_db.ir.preprocess import CardInput, preprocess
from ocg_card_db.ir.validate import KnownNames, finalize, rules_only

TEXT = (
    "チューナーを含むモンスター２体以上\n"
    "このカード名の①の効果は１ターンに１度しか使用できない。\n"
    "①：このカードがL召喚した場合に発動できる。デッキから「架空竜」モンスター１体を特殊召喚する。\n"
    "②：このカードのカード名は、フィールド・墓地に存在する限り「架空の長」として扱う。"
)
PRE = preprocess(CardInput(1, "架空竜ロード", TEXT, monster_types=frozenset({"効果", "リンク"})))
KNOWN = KnownNames.of(["架空竜ロード", "架空の長", "死者の復活"])


def good() -> dict[str, Any]:
    return {
        "cid": 1,
        "summon": {"normal_summonable": False, "materials": {"method": "link", "min": 2}},
        "effects": [
            {
                "label": "1",
                "kind": "trigger",
                "frequency": {"scope": "name_per_turn"},
                "events": [{"event": "link_summoned"}],
                "actions": [
                    {
                        "verb": "special_summon",
                        "from_zones": ["deck"],
                        "object": {"filter": {"op": "archetype", "name": "架空竜"}},
                        "span": {"quote": "デッキから「架空竜」モンスター１体を特殊召喚する"},
                    }
                ],
            },
            {"label": "2", "kind": "rule"},
        ],
    }


def run(data: dict[str, Any]) -> tuple[str, tuple[str, ...]]:
    result = finalize(CardBody.model_validate(data), PRE, "h" * 64, KNOWN)
    return result.status, result.reasons


def test_good_card_is_extracted_with_resolved_spans() -> None:
    result = finalize(CardBody.model_validate(good()), PRE, "h" * 64, KNOWN)
    assert result.status == "extracted", result.reasons
    action_span = result.ir.effects[0].actions[0].span
    assert action_span is not None and action_span.quote is None
    assert PRE.text[action_span.start : action_span.end].startswith("デッキから")
    effect_span = result.ir.effects[1].span
    assert effect_span is not None and PRE.text[effect_span.start :].startswith("②：")
    assert [a.name for a in result.ir.name_aliases] == ["架空の長"]
    assert result.ir.name_aliases[0].zones == ["field", "gy"]


def test_effect_label_mismatch() -> None:
    data = good()
    data["effects"].pop()
    status, reasons = run(data)
    assert status == "needs_review"
    assert any(r.startswith("effect_labels_mismatch") for r in reasons)


def test_low_coverage_when_an_effect_is_missing() -> None:
    data = good()
    data["effects"].pop(0)
    _, reasons = run(data)
    assert any(r.startswith("low_coverage") for r in reasons)


def test_frequency_mismatch() -> None:
    data = good()
    del data["effects"][0]["frequency"]
    data["effects"][1]["frequency"] = {"scope": "per_duel"}
    _, reasons = run(data)
    assert "frequency_mismatch: 1 expected name_per_turn got None" in reasons
    assert "frequency_mismatch: 2 expected none got per_duel" in reasons


def test_material_mismatch_and_unsupported() -> None:
    data = good()
    data["summon"] = {"normal_summonable": False}
    data["unsupported"] = [{"note": "?"}]
    _, reasons = run(data)
    assert "material_mismatch" in reasons
    assert "unsupported: 1" in reasons


def test_unresolved_references_and_missing_quote() -> None:
    data = good()
    action = data["effects"][0]["actions"][0]
    action["object"]["filter"] = {
        "op": "or",
        "args": [{"op": "name", "name": "存在しない札"}, {"op": "archetype", "name": "幻の族"}],
    }
    action["span"] = {"quote": "テキストにない文"}
    status, reasons = run(data)
    assert status == "needs_review"
    assert "unresolved_card: 存在しない札" in reasons
    assert "unresolved_archetype: 幻の族" in reasons
    assert any(r.startswith("span_not_found") for r in reasons)


def test_rules_only_card() -> None:
    pre = preprocess(
        CardInput(9, "けもの", "翼のある架空のけもの。", monster_types=frozenset({"通常"}))
    )
    ir = rules_only(9, pre, "h" * 64, normal_summonable=True)
    assert ir.effects == [] and ir.summon.normal_summonable


def test_summon_limit_and_text_defined_token() -> None:
    text = (
        "チューナー＋チューナー以外のモンスター１体以上\n"
        "自分は「架空の業神」を１ターンに１度しか特殊召喚できず、"
        "その①の効果は１ターンに１度しか使用できない。"
        "①：このカードが除外された場合に発動できる。"
        "自分フィールドに「架空トークン」（炎・星１・攻／守０）１体を特殊召喚する。"
    )
    pre = preprocess(
        CardInput(2, "架空の業神", text, monster_types=frozenset({"効果", "シンクロ"}))
    )
    data = {
        "cid": 2,
        "summon": {"normal_summonable": False, "materials": {"method": "synchro"}},
        "effects": [
            {
                "label": "1",
                "kind": "trigger",
                "frequency": {"scope": "name_per_turn"},
                "events": [{"event": "banished"}],
                "actions": [
                    {
                        "verb": "token_summon",
                        "object": {"filter": {"op": "name", "name": "架空トークン"}},
                    }
                ],
            }
        ],
    }
    result = finalize(CardBody.model_validate(data), pre, "h" * 64, KNOWN)
    assert result.status == "extracted", result.reasons
    assert result.ir.summon.once_per_turn


def test_repeated_labels_are_renamed_and_flagged() -> None:
    data = good()
    data["effects"].append({"label": "2", "kind": "continuous"})
    result = finalize(CardBody.model_validate(data), PRE, "h" * 64, KNOWN)
    assert result.status == "needs_review"
    assert "duplicate_effect_label" in result.reasons
    assert [e.label for e in result.ir.effects] == ["1", "2", "2#2"]


def test_activation_limited_spell_and_hand_material_without_material_line() -> None:
    text = (
        "このカード名のカードは１ターンに１枚しか発動できない。\n"
        "①：手札のこのカードもS素材にできる。"
    )
    pre = preprocess(
        CardInput(3, "架空の札", text, monster_types=frozenset({"効果", "チューナー"}))
    )
    data = {
        "cid": 3,
        "summon": {
            "materials": {
                "method": "synchro",
                "extra_sources": [{"zone": "hand", "subject": "self"}],
            }
        },
        "effects": [{"label": "1", "kind": "rule", "frequency": {"scope": "name_per_turn"}}],
    }
    result = finalize(CardBody.model_validate(data), pre, "h" * 64, KNOWN)
    assert result.status == "extracted", result.reasons


def test_procedure_limit_on_the_procedure_effect() -> None:
    text = (
        "このカード名の、①の方法による特殊召喚は１ターンに１度しかできない。\n"
        "①：このカードは手札から特殊召喚できる。"
    )
    pre = preprocess(CardInput(4, "架空の闘士", text, monster_types=frozenset({"効果"})))
    data = {
        "cid": 4,
        "effects": [{"label": "1", "kind": "rule", "frequency": {"scope": "name_per_turn"}}],
    }
    result = finalize(CardBody.model_validate(data), pre, "h" * 64, KNOWN)
    assert not any(r.startswith("frequency_mismatch") for r in result.reasons), result.reasons


FACE_UP_ONCE_TEXT = (
    "このカード名の①の効果は１ターンに１度しか使用できない。\n"
    "①：このカードが表側表示で存在する限り１度だけ、効果が発動した時に発動できる。その発動を無効にする。"
)


@pytest.mark.parametrize(
    ("scopes", "expected"),
    [
        (["name_per_turn", "while_face_up_once"], []),
        (["while_face_up_once"], ["frequency_mismatch: 1 expected name_per_turn"]),
        (["name_per_turn"], ["frequency_mismatch: 1 expected while_face_up_once"]),
    ],
)
def test_while_face_up_once_alongside_name_limit(scopes: list[str], expected: list[str]) -> None:
    """Both limits apply (《ファイアウォール・ドラゴン》①); neither may replace the other."""
    pre = preprocess(
        CardInput(5, "架空の男爵", FACE_UP_ONCE_TEXT, monster_types=frozenset({"効果"}))
    )
    data = {
        "cid": 5,
        "effects": [{"label": "1", "kind": "quick", "frequencies": [{"scope": s} for s in scopes]}],
    }
    result = finalize(CardBody.model_validate(data), pre, "h" * 64, KNOWN)
    got = [r for r in result.reasons if r.startswith("frequency_mismatch")]
    assert [r.split(" got ")[0] for r in got] == expected, got


def test_legacy_single_frequency_is_read_as_list() -> None:
    body = CardBody.model_validate(
        {"cid": 5, "effects": [{"label": "1", "kind": "quick", "frequency": {"scope": "per_duel"}}]}
    )
    assert [f.scope for f in body.effects[0].frequencies] == ["per_duel"]
    assert "frequency" not in body.effects[0].dump()


PREAMBLE_TEXT = (
    "レベル７モンスター×２\n"
    "このカードは融合・X・L召喚の素材にできない。\n"
    "①：このカードは他のカードの効果を受けない。"
)


def test_preamble_rule_as_effect_zero() -> None:
    """A rule line before ① may be a "0" rule effect without a label mismatch."""
    pre = preprocess(CardInput(6, "架空の天", PREAMBLE_TEXT, monster_types=frozenset({"効果"})))
    restriction = {
        "who": "both",
        "kind": "cannot",
        "action": "use_as_material",
        "subject": {"ref": "self"},
        "material_for": ["fusion", "xyz", "link"],
        "duration": "permanent",
    }
    data: dict[str, Any] = {
        "cid": 6,
        "effects": [
            {"label": "0", "kind": "rule", "restrictions": [restriction]},
            {"label": "1", "kind": "continuous"},
        ],
    }
    result = finalize(CardBody.model_validate(data), pre, "h" * 64, KNOWN)
    assert not any(r.startswith("effect_labels_mismatch") for r in result.reasons), result.reasons
    data["effects"][0]["actions"] = [{"verb": "draw"}]
    result = finalize(CardBody.model_validate(data), pre, "h" * 64, KNOWN)
    assert any(r.startswith("effect_labels_mismatch") for r in result.reasons)


def test_pendulum_quote_without_source_is_found() -> None:
    pre = preprocess(
        CardInput(
            7,
            "架空の振り子",
            "①：このカードが召喚した場合に発動できる。自分は１枚ドローする。",
            pendulum_text="①：このカードを破壊し、自分は２枚ドローする。",
            monster_types=frozenset({"効果", "ペンデュラム"}),
        )
    )
    data = {
        "cid": 7,
        "effects": [
            {
                "label": "1",
                "kind": "trigger",
                "actions": [{"verb": "draw", "span": {"quote": "自分は１枚ドローする"}}],
            },
            {
                "label": "P1",
                "kind": "ignition",
                "actions": [{"verb": "draw", "span": {"quote": "自分は２枚ドローする"}}],
            },
        ],
    }
    result = finalize(CardBody.model_validate(data), pre, "h" * 64, KNOWN)
    assert not any(r.startswith("span_not_found") for r in result.reasons), result.reasons
    span = result.ir.effects[1].actions[0].span
    assert span is not None and span.source == "pendulum_text" and span.resolved


def test_preamble_rule_counts_for_coverage() -> None:
    pre = preprocess(
        CardInput(6, "架空の天", PREAMBLE_TEXT, monster_types=frozenset({"効果", "エクシーズ"}))
    )
    restriction = {
        "who": "both",
        "kind": "cannot",
        "action": "use_as_material",
        "subject": {"ref": "self"},
        "duration": "permanent",
        "span": {"quote": "このカードは融合・X・L召喚の素材にできない"},
    }
    data = {
        "cid": 6,
        "summon": {"materials": {"method": "xyz", "min": 2, "max": 2}},
        "effects": [
            {"label": "0", "kind": "rule", "restrictions": [restriction]},
            {"label": "1", "kind": "continuous"},
        ],
    }
    result = finalize(CardBody.model_validate(data), pre, "h" * 64, KNOWN)
    assert not any(r.startswith("low_coverage") for r in result.reasons), result.reasons


def test_treated_as_sentence_is_covered_as_a_whole() -> None:
    text = (
        "このカード名はルール上「架空印」カード、「架空教」カードとしても扱う。\n"
        "①：自分は１枚ドローする。"
    )
    pre = preprocess(CardInput(8, "架空の堕天", text, is_monster=False))
    data = {
        "cid": 8,
        "archetypes": [
            {"name": "架空印", "relation": "treated_as"},
            {"name": "架空教", "relation": "treated_as"},
        ],
        "effects": [{"label": "1", "kind": "ignition", "actions": [{"verb": "draw"}]}],
    }
    known = KnownNames.of(["架空の堕天", "架空印の剣", "架空教の盾"])
    result = finalize(CardBody.model_validate(data), pre, "h" * 64, known)
    assert not any(r.startswith("low_coverage") for r in result.reasons), result.reasons


def test_free_text_escapes_need_review() -> None:
    """verb other, condition other and tags outside the catalog (vocabulary.md rule 4)."""
    pre = preprocess(
        CardInput(10, "架空の謎", "①：自分は１枚ドローする。", monster_types=frozenset({"効果"}))
    )
    data: dict[str, Any] = {
        "cid": 10,
        "effects": [
            {
                "label": "1",
                "kind": "ignition",
                "conditions": [{"kind": "other", "note": "x"}],
                "actions": [{"verb": "other"}],
                "annotations": [{"pattern": "random"}, {"pattern": "made_up_tag"}],
            }
        ],
    }
    reasons = finalize(CardBody.model_validate(data), pre, "h" * 64, KNOWN).reasons
    assert "unsupported_verb_other" in reasons
    assert "unsupported_condition_other" in reasons
    assert "unknown_tag: made_up_tag" in reasons
    assert not any("random" in r for r in reasons)


def test_numbered_summon_procedure_is_not_a_missing_effect() -> None:
    """「①：〜場合、このカードは手札から特殊召喚できる」 is a procedure (パンクラトプス型)."""
    text = (
        "①：相手フィールドのモンスターの数が自分より多い場合、このカードは手札から特殊召喚できる。\n"
        "②：自分は１枚ドローする。"
    )
    pre = preprocess(CardInput(12, "架空の格闘家", text, monster_types=frozenset({"効果"})))
    data = {
        "cid": 12,
        "summon": {"alt_procedures": [{"from_zones": ["hand"]}]},
        "effects": [{"label": "2", "kind": "ignition", "actions": [{"verb": "draw"}]}],
    }
    result = finalize(CardBody.model_validate(data), pre, "h" * 64, KNOWN)
    assert not any(r.startswith("effect_labels_mismatch") for r in result.reasons), result.reasons
