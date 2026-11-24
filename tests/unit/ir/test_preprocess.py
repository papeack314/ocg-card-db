"""Preprocessing tests. Texts are short fictional sentences in the official style."""

from ocg_card_db.ir.preprocess import (
    CardInput,
    effect_labels,
    limited_labels,
    marker_label,
    preprocess,
)

LINK = (
    "チューナーを含むモンスター２体以上\n"
    "このカード名の①③の効果はそれぞれ１ターンに１度しか使用できない。\n"
    "①：このカードがL召喚した場合に発動できる。デッキから「架空竜」モンスター１体を特殊召喚する。\n"
    "②：このカードが「架空竜」カードを装備している限り、相手は墓地のモンスターの効果を発動できない。\n"
    "③：自分フィールドの装備カード１枚を墓地へ送って発動できる。その効果を無効にする。"
)


def card(text: str, **kwargs: object) -> CardInput:
    return CardInput(cid=1, name="テスト", text=text, **kwargs)  # type: ignore[arg-type]


def test_marker_label() -> None:
    assert marker_label("③") == "3"
    assert marker_label("①", pendulum=True) == "P1"


def test_link_monster_segments_material_and_frequency() -> None:
    pre = preprocess(card(LINK, monster_types=frozenset({"効果", "リンク"})))
    assert effect_labels(pre) == ("1", "2", "3")
    assert pre.material_line is not None
    assert pre.slice(pre.material_line) == "チューナーを含むモンスター２体以上"
    assert limited_labels(pre) == {"1": "name_per_turn", "3": "name_per_turn"}
    first = pre.segments[0]
    assert pre.slice(first.range).startswith("①：このカードがL召喚した場合")
    assert first.activation_end is not None
    assert pre.text[first.activation_end :].startswith("デッキから")
    assert pre.segments[1].activation_end is None
    assert not pre.slice(pre.segments[2].range).endswith("\n")
    assert [r.name for r in pre.references] == ["架空竜", "架空竜"]
    ref = pre.references[0]
    assert pre.slice(ref.range) == "架空竜"


def test_shared_limit() -> None:
    text = (
        "このカード名の①②の効果は１ターンに１度、いずれか１つしか使用できない。\n"
        "①：発動できる。カードを１枚ドローする。\n②：発動できる。カードを１枚ドローする。"
    )
    pre = preprocess(card(text, monster_types=frozenset({"効果"})))
    (clause,) = pre.frequencies
    assert clause.shared and clause.labels == ("1", "2")


def test_per_duel_and_per_chain() -> None:
    text = (
        "このカード名の、①の効果は１ターンに１度しか使用できず、②の効果はデュエル中に１度しか使用できない。\n"
        "①：発動できる。\n②：発動できる。"
    )
    pre = preprocess(card(text))
    assert limited_labels(pre) == {"1": "name_per_turn", "2": "per_duel"}
    chain = preprocess(
        card(
            "このカード名の①②の効果は、それぞれ１ターンに１度しか使用できず、同一チェーン上では発動できない。\n"
            "①：発動できる。\n②：発動できる。"
        )
    )
    scopes = {c.scope for c in chain.frequencies}
    assert scopes == {"name_per_turn", "per_chain"}


def test_two_uses_per_turn() -> None:
    pre = preprocess(card("このカード名の①の効果は１ターンに２度まで使用できる。\n①：発動できる。"))
    assert pre.frequencies[0].count == 2


def test_card_activation_and_summon_procedure_limits() -> None:
    spell = preprocess(
        card(
            "このカード名のカードは１ターンに１枚しか発動できない。\n①：発動できる。",
            is_monster=False,
        )
    )
    assert spell.frequencies[0].target == "card_activation"
    proc = preprocess(
        card(
            "このカード名の、①の方法による特殊召喚は１ターンに１度しかできず、②の効果は１ターンに１度しか使用できない。\n"
            "①：このカードは手札から特殊召喚できる。\n②：発動できる。"
        )
    )
    targets = {(c.target, c.labels) for c in proc.frequencies}
    assert targets == {("summon_procedure", ("procedure:1",)), ("effect", ("2",))}


def test_inline_once_per_turn() -> None:
    pre = preprocess(card("①：１ターンに１度、発動できる。カードを１枚ドローする。"))
    assert limited_labels(pre) == {"1": "card_per_turn"}


def test_alias_and_treated_as() -> None:
    text = (
        "このカード名はルール上「甲」、「乙」カードとしても扱う。\n"
        "①：このカードのカード名は、フィールド・墓地に存在する限り「架空の女王」として扱う。"
    )
    pre = preprocess(card(text))
    assert [r.name for r in pre.treated_as_archetypes] == ["甲", "乙"]
    (alias,) = pre.aliases
    assert alias.name == "架空の女王"
    assert alias.zones_phrase == "フィールド・墓地に存在する限り"


def test_summon_conditions_and_procedure_lines() -> None:
    text = (
        "架空モンスター＋魔法使い族モンスター\n"
        "このカードは融合召喚及び以下の方法でのみEXデッキから特殊召喚できる。\n"
        "●自分フィールドのモンスター２体を墓地へ送った場合に特殊召喚できる。\n"
        "①：発動できる。"
    )
    pre = preprocess(card(text, monster_types=frozenset({"融合", "効果"})))
    assert len(pre.summon_lines) == 2
    assert effect_labels(pre) == ("1",)


def test_pendulum_effects_are_labelled_separately() -> None:
    pre = preprocess(
        card(
            "①：発動できる。",
            pendulum_text="このカード名のP効果は１ターンに１度しか使用できない。\n①：発動できる。",
            monster_types=frozenset({"効果", "ペンデュラム"}),
        )
    )
    assert effect_labels(pre) == ("1", "P1")
    assert limited_labels(pre) == {"P1": "name_per_turn"}
    assert pre.segments[1].range.source == "pendulum_text"


def test_normal_monster_has_no_effects() -> None:
    pre = preprocess(card("翼を持つ架空のけもの。", monster_types=frozenset({"通常"})))
    assert not pre.has_effects
    assert pre.segments == ()


def test_unnumbered_effect() -> None:
    pre = preprocess(card("このカードが破壊された時、カードを１枚ドローする。"))
    assert effect_labels(pre) == ("0",)
    assert "unnumbered_effect" in pre.notes


def test_effects_without_line_breaks() -> None:
    pre = preprocess(
        card("このカードは架空の効果でのみ特殊召喚できる。①：発動できる。②：発動できる。")
    )
    assert effect_labels(pre) == ("1", "2")
    assert len(pre.summon_lines) == 1


def test_rule_name_is_an_alias_not_an_archetype() -> None:
    pre = preprocess(card("このカード名はルール上「架空の元祖」としても扱う。\n①：発動できる。"))
    assert [a.name for a in pre.aliases] == ["架空の元祖"]
    assert pre.treated_as_archetypes == ()


def test_per_name_summon_limit_with_old_frequency_wording() -> None:
    text = (
        "チューナー＋チューナー以外のモンスター１体以上\n"
        "自分は「架空の業神」を１ターンに１度しか特殊召喚できず、"
        "その②の効果は１ターンに１度しか使用できない。"
        "①：このカードが特殊召喚に成功した場合に発動できる。カードを１枚ドローする。"
        "②：このカードが除外された場合に発動できる。"
        "自分フィールドに「架空トークン」（炎・星１・攻／守０）１体を特殊召喚する。"
    )
    pre = preprocess(card(text, monster_types=frozenset({"効果", "シンクロ"})))
    assert pre.summon_limit is not None
    assert pre.slice(pre.summon_limit) == "自分は「架空の業神」を１ターンに１度しか特殊召喚できず"
    assert limited_labels(pre) == {"2": "name_per_turn"}


def test_summon_limit_after_another_summon_condition() -> None:
    text = (
        "カード名が異なるモンスター２体\n"
        "このカードはL召喚でしか特殊召喚できず、自分は「架空姫」を１ターンに１度しか特殊召喚できない。\n"
        "①：このカードの攻撃力は１００アップする。"
    )
    pre = preprocess(card(text, monster_types=frozenset({"効果", "リンク"})))
    assert pre.summon_limit is not None
    assert [pre.slice(r) for r in pre.summon_lines] == ["このカードはL召喚でしか特殊召喚できず"]
    assert pre.frequencies == ()


def test_activation_limit_with_zu_and_granted_once_per_turn() -> None:
    text = (
        "このカード名のカードは１ターンに１枚しか発動できず、"
        "このカード名の②の効果は１ターンに１度しか使用できない。\n"
        "①：このカードの発動時の効果処理として、カードを１枚ドローできる。\n"
        "②：このカードの効果を得る。\n●１体以上：１ターンに１度、発動できる。カードを１枚ドローする。"
    )
    pre = preprocess(card(text, is_monster=False))
    assert [c.target for c in pre.frequencies] == ["card_activation", "effect"]
    assert limited_labels(pre) == {"2": "name_per_turn"}
    assert all(c.scope != "card_per_turn" for c in pre.frequencies)


def test_summon_method_sentence_after_cannot_normal_summon() -> None:
    text = "このカードは通常召喚できない。「架空の鏡」の効果で特殊召喚できる。"
    pre = preprocess(card(text, monster_types=frozenset({"効果", "特殊召喚"})))
    assert len(pre.summon_lines) == 2
    assert effect_labels(pre) == ()


def test_material_rule_sentences_are_summon_lines() -> None:
    text = (
        "チューナー＋チューナー以外のモンスター１体以上\n"
        "このカードをS召喚する場合、自分フィールドの「架空」モンスター１体をチューナーとして扱う事ができる。\n"
        "①：このカードの攻撃力は１００アップする。"
    )
    pre = preprocess(card(text, monster_types=frozenset({"効果", "シンクロ"})))
    assert len(pre.summon_lines) == 1


def test_activation_permit_lines() -> None:
    text = (
        "自分フィールドにカードが存在しない場合、このカードの発動は手札からもできる。\n"
        "①：相手フィールドの表側表示モンスター１体を対象として発動できる。その効果を無効にする。"
    )
    pre = preprocess(card(text, is_monster=False))
    assert [pre.slice(r) for r in pre.permit_lines] == [
        "自分フィールドにカードが存在しない場合、このカードの発動は手札からもできる。"
    ]
    assert effect_labels(pre) == ("1",)


def test_rule_name_alias_without_mo() -> None:
    """「このカード名はルール上「X」として扱う」 is an alias, not an unnumbered effect."""
    pre = preprocess(
        CardInput(
            9,
            "架空の鳥人・SB",
            "このカード名はルール上「架空の鳥人」として扱う。",
            monster_types=frozenset({"通常"}),
        )
    )
    assert [a.name for a in pre.aliases] == ["架空の鳥人"]
    assert not pre.segments
