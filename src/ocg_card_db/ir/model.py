"""Pydantic models of the Effect IR (see specs/002-effect-ir/data-model.md).

The same models serve three purposes: the JSON Schema handed to the language model,
validation before storage, and loading gold data. Spans are produced by the language
model as quotes and resolved to character offsets before storage (``resolve_spans``),
so stored documents and gold files never contain card text.
"""

import copy
from collections.abc import Iterator
from typing import Annotated, Any, Literal, cast, get_args

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ocg_card_db import masters
from ocg_card_db.ir.vocab import EventType, Verb, Zone

IR_VERSION = 3

AttributeName = Literal["光属性", "闇属性", "水属性", "炎属性", "地属性", "風属性", "神属性"]
RaceName = Literal[
    "ドラゴン族",
    "アンデット族",
    "悪魔族",
    "炎族",
    "海竜族",
    "岩石族",
    "機械族",
    "魚族",
    "恐竜族",
    "昆虫族",
    "獣族",
    "獣戦士族",
    "植物族",
    "水族",
    "戦士族",
    "鳥獣族",
    "天使族",
    "魔法使い族",
    "雷族",
    "爬虫類族",
    "サイキック族",
    "幻神獣族",
    "創造神族",
    "幻竜族",
    "サイバース族",
    "幻想魔族",
]
MonsterTypeName = Literal[
    "normal",
    "effect",
    "fusion",
    "ritual",
    "synchro",
    "xyz",
    "link",
    "pendulum",
    "tuner",
    "toon",
    "spirit",
    "union",
    "gemini",
    "flip",
    "token",
]
SpellTrapTypeName = Literal[
    "normal", "quick_play", "continuous", "equip", "field", "ritual", "counter"
]
Controller = Literal["self", "opponent", "either"]


class IRModel(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=False)

    def dump(self) -> dict[str, Any]:
        """JSON-compatible dict without ``None`` fields, except where ``None`` is meaningful.

        ``exclude_none=True`` is not safe here: ``Count.max=None`` ("or more") would come back
        as the default ``1``.
        """
        data: dict[str, Any] = self.model_dump(mode="json")
        return _prune(self, data)


def _prune(model: BaseModel, data: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    fields = type(model).model_fields
    for name, value in data.items():
        attr = getattr(model, name, None)
        info = fields.get(name)
        if value is None and info is not None and info.default is None:
            continue
        out[name] = _prune_value(attr, value)
    return out


def _prune_value(attr: Any, value: Any) -> Any:
    if isinstance(attr, BaseModel) and isinstance(value, dict):
        return _prune(attr, value)
    if isinstance(attr, list | tuple) and isinstance(value, list):
        return [_prune_value(a, v) for a, v in zip(attr, value, strict=True)]
    return value


# ---------------------------------------------------------------- spans


class Span(IRModel):
    """A range of the card text. ``quote`` is only used between the model and resolution."""

    source: Literal["text", "pendulum_text"] = "text"
    start: int | None = Field(default=None, ge=0)
    end: int | None = Field(default=None, ge=0)
    quote: str | None = Field(
        default=None, description="Exact substring of the card text this element comes from."
    )

    @model_validator(mode="after")
    def _check_range(self) -> Span:
        if self.start is not None and self.end is not None and self.start >= self.end:
            raise ValueError("Span.start must be less than Span.end")
        return self

    @property
    def resolved(self) -> bool:
        return self.start is not None and self.end is not None


# ---------------------------------------------------------------- filters


class FAnd(IRModel):
    op: Literal["and"]
    args: list[Filter]


class FOr(IRModel):
    op: Literal["or"]
    args: list[Filter]


class FNot(IRModel):
    op: Literal["not"]
    arg: Filter


class FCardType(IRModel):
    op: Literal["card_type"]
    values: list[Literal["monster", "spell", "trap"]]


class FMonsterType(IRModel):
    op: Literal["monster_type"]
    values: list[MonsterTypeName]


class FSpellTrapType(IRModel):
    op: Literal["spell_trap_type"]
    values: list[SpellTrapTypeName]


class FAttribute(IRModel):
    op: Literal["attribute"]
    values: list[AttributeName]


class FRace(IRModel):
    op: Literal["race"]
    values: list[RaceName]


class FStat(IRModel):
    """Numeric range on level, rank, link rating, ATK, DEF or pendulum scale."""

    op: Literal["level", "rank", "link", "atk", "def", "pendulum_scale"]
    min: int | None = None
    max: int | None = None
    original: bool = Field(
        default=False,
        description="「元々の攻撃力が１５００以下」 (the printed value, not the current one).",
    )

    @model_validator(mode="after")
    def _check_range(self) -> FStat:
        if self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError("min must not exceed max")
        return self


class FArchetype(IRModel):
    """A 「X」 card / monster: member of archetype X (by name or rule)."""

    op: Literal["archetype"]
    name: str


class FName(IRModel):
    """A card with exactly this name (aliases count)."""

    op: Literal["name"]
    name: str


class FNameMentions(IRModel):
    """A card whose text mentions the given card name (「X」のカード名が記された)."""

    op: Literal["name_mentions"]
    name: str


class FState(IRModel):
    op: Literal["state"]
    value: Literal[
        "face_up",
        "face_down",
        "attack_position",
        "defense_position",
        "normal_summoned",
        "special_summoned",
        "fusion_summoned",
        "synchro_summoned",
        "xyz_summoned",
        "link_summoned",
        "ritual_summoned",
        "equipped",
        "equip_card",
        "co_linked",
        "linked",
        "has_xyz_material",
        "in_center_main_monster_zone",
        "token",
        "not_token",
        "this_card",
        "pendulum_summoned",
        "in_this_link_zone",
        "co_linked_with_this",
        "in_extra_monster_zone",
    ]
    """this_card: this card itself (「このカード以外」 → not this_card); in_this_link_zone:
    「このカードのリンク先の」; co_linked_with_this: 「このカードと相互リンクしている」;
    in_extra_monster_zone: 「EXモンスターゾーンに存在する」."""


class FSameAs(IRModel):
    """Shares (or differs in) a property with another object of the same effect."""

    op: Literal["same_as", "different_from"]
    property: Literal["name", "original_name", "attribute", "race", "level", "type"]
    ref: Literal[
        "self", "triggering_card", "previous_object", "other_material", "previously_chosen"
    ]
    """previously_chosen: chosen earlier by the same effect in its period.

    「同じ属性のモンスターは除外できない」 → property attribute, ref previously_chosen.
    """


class FUnknown(IRModel):
    """A condition the vocabulary cannot express."""

    op: Literal["unknown"]
    note: str


Filter = Annotated[
    FAnd
    | FOr
    | FNot
    | FCardType
    | FMonsterType
    | FSpellTrapType
    | FAttribute
    | FRace
    | FStat
    | FArchetype
    | FName
    | FNameMentions
    | FState
    | FSameAs
    | FUnknown,
    Field(discriminator="op"),
]


# ---------------------------------------------------------------- shared parts


class Count(IRModel):
    """Number of objects. ``max=None`` means "as many as possible" / "or more"."""

    min: int = Field(default=1, ge=0)
    max: int | None = Field(default=1, ge=0)
    per: Quantity | None = Field(
        default=None,
        description=(
            "The upper bound is this quantity "
            "(「相互リンク先のモンスターの数まで」 → min 1, max null, per co_linked_monsters; "
            "「ドローした数だけ」 → per previous_count)."
        ),
    )

    @model_validator(mode="after")
    def _check_range(self) -> Count:
        if self.max is not None and self.min > self.max:
            raise ValueError("Count.min must not exceed Count.max")
        return self


Spot = Literal["this_link_zone"]
"""A place on the field relative to this card: 「このカードのリンク先」 (other places are tags)."""


class Subject(IRModel):
    """The cards or effect an action, event or condition is about."""

    ref: Literal[
        "self",
        "cards",
        "triggering_card",
        "triggering_effect",
        "previous_object",
        "handled_by_this",
        "effects",
        "player",
    ] = Field(
        default="cards",
        description=(
            "effects: effects "
            "described by `includes_any` / `filter` (「融合召喚する効果を含む自分の効果」); "
            "previous_object: handled earlier by the same effect; handled_by_this: handled earlier "
            "by this card's effects "
            "(「このカードの効果で特殊召喚したモンスター」, "
            "「このカードの効果で装備したモンスター」)."
        ),
    )
    filter: Filter | None = None
    controller: Controller | None = None
    zones: list[Zone] = Field(default_factory=list)
    spot: Spot | None = Field(
        default=None,
        description="「このカードと同じ縦列の」 → this_column; 「リンク先の」 → this_link_zone.",
    )
    includes_any: list[Action] = Field(
        default_factory=list,
        description=(
            "For ref triggering_effect: the effect contains at least one of these actions "
            "(「以下のいずれかの効果を含む」, 「デッキからカードを手札に加える効果を含む」 → "
            "[add_to_hand from deck])."
        ),
    )


QuantityKind = Literal[
    "cards",
    "materials_used",
    "linked_monsters",
    "co_linked_monsters",
    "xyz_materials",
    "distinct_attributes",
    "distinct_races",
    "distinct_names",
    "counters",
    "level",
    "rank",
    "link_rating",
    "previous_count",
    "excess",
]


class Quantity(IRModel):
    """A number counted on the board (「〜の数」「〜の種類の数」).

    cards: number of `subject` cards; materials_used: number of materials this card was summoned
    with (「L素材としたモンスターの数」); linked_monsters / co_linked_monsters: monsters this card
    points to / is co-linked with; distinct_*: number of kinds among `subject` cards
    (「属性の種類×300」); previous_count: the number of cards the previous action handled
    (「ドローした数だけ」); excess: by how much a `quantity` condition of the same effect is
    exceeded
    (「その差分だけ」). Sums, maxima, LP differences, damage values and offsets are tags
    (`quantity_detail`, `count_detail`).
    """

    of: QuantityKind
    subject: Subject | None = None


class Condition(IRModel):
    kind: Literal[
        "cards_exist",
        "cards_not_exist",
        "self_state",
        "self_equipped_with",
        "quantity",
        "summoned_with_material",
        "summoned_by",
        "activated_this_turn",
        "summoned_this_turn",
        "previous_action_done",
        "event_this_turn",
        "turn",
        "phase",
        "lp",
        "any_of",
        "other",
    ] = Field(
        description=(
            "any_of: one of the conditions in `any_of` holds "
            "(「〜か、〜場合」「〜または〜が存在する」); "
            "quantity: `quantity` is within `count` (「リンク先のモンスターが２体以上」); "
            "summoned_with_material: this card was summoned using materials matching `subject` "
            "(「光属性モンスターを素材としてX召喚した」; "
            "「自分フィールドのモンスターのみを素材として」 → subject zones [field], note 'only'); "
            "summoned_by: summoned by `subject` (a card or effect, 「魔法カードの効果で」); "
            "activated_this_turn: `subject` effects were activated this turn; "
            "summoned_this_turn: `subject` cards were summoned this turn "
            "(「召喚・特殊召喚したターン」; "
            "use the state filter for the method, e.g. pendulum_summoned); "
            "previous_action_done: the previous action of this effect was done "
            "(「この効果でモンスターを破壊した場合、さらに〜」, put on that later action); "
            "event_this_turn: `event` happened this turn (「Xモンスターが戦闘を行ったターン」 "
            "「自分のモンスターがリリースされたターン」; "
            "「前のターンに」 adds the tag turn_offset)."
        )
    )
    subject: Subject | None = None
    count: Count | None = None
    quantity: Quantity | None = None
    event: EventSpec | None = Field(
        default=None, description="kind event_this_turn: the event that must have happened."
    )
    than: Quantity | None = Field(
        default=None,
        description=(
            "kind quantity: compare `quantity` with this one plus `offset` instead of `count` "
            "(「自分の手札の数が相手フィールドのカードの数＋６より多い」 → quantity hand cards, "
            "than opponent's field cards, offset 6, compare more)."
        ),
    )
    offset: int = 0
    compare: Literal["more", "at_least", "equal", "less", "at_most"] | None = None
    negate: bool = Field(
        default=False, description="「〜でなければ」「〜場合を除き」: the condition must not hold."
    )
    any_of: list[Condition] = Field(
        default_factory=list, description="kind any_of: the alternatives (at least two)."
    )
    note: str | None = None
    span: Span | None = None


FrequencyKind = Literal[
    "name_per_turn",
    "card_per_turn",
    "per_duel",
    "per_chain",
    "while_face_up_once",
]


class Frequency(IRModel):
    scope: FrequencyKind
    count: int = Field(default=1, ge=1)
    shared_with: list[str] = Field(
        default_factory=list, description="Labels of effects sharing the limit (いずれか1つしか)."
    )


class Timing(IRModel):
    turn: Literal["own", "opponent", "either"] | None = None
    phases: list[
        Literal["draw", "standby", "main", "battle", "battle_step", "damage_step", "end"]
    ] = Field(
        default_factory=list,
        description="battle_step: 「バトルステップに」 (in the battle phase, like damage_step).",
    )
    opponent_turn_if: list[Condition] | None = Field(
        default=None,
        description=(
            "「（〜場合、この効果は相手ターンでも発動できる）」: the effect may also be "
            "activated in the opponent's turn when these conditions hold ([] = always). "
            "Keep `kind` as written."
        ),
    )
    delayed_to: Literal["next_own_standby", "next_standby", "end_phase", "next_own_turn"] | None = (
        Field(
            default=None,
            description=(
                "「〜場合、次の自分スタンバイフェイズに発動できる」: activated later, at this time."
            ),
        )
    )


class EventSpec(IRModel):
    event: EventType
    subject: Subject = Field(default_factory=lambda: Subject(ref="self"))
    from_zone: Zone | None = None
    to_zone: Zone | None = None
    cause: Literal["effect", "battle", "cost", "material"] | None = None
    as_material_for: Literal["fusion", "synchro", "xyz", "link", "ritual"] | None = Field(
        default=None, description="For material events: which summon (「S素材として」 → synchro)."
    )
    by: Literal["self", "opponent", "any"] | None = None
    by_effect_of: Filter | None = Field(
        default=None, description="「魔法カードの効果で融合召喚した場合」 → card_type [spell]."
    )
    direct_attack: bool = Field(
        default=False,
        description=(
            "attack_declared / battle_damage: only a direct attack (「直接攻撃宣言した時」)."
        ),
    )
    counterpart: Subject | None = Field(
        default=None,
        description=(
            "The other card of the event: the attacking monster, the monster that destroyed it, "
            "the card whose effect targeted it (「戦士族モンスターの攻撃で破壊された場合」 → "
            "filter race 戦士族; 「相手の効果の対象になった時」 → controller opponent)."
        ),
    )


Until = Literal[
    "turn_end",
    "end_phase",
    "next_standby",
    "next_own_standby",
    "next_turn_end_phase",
    "next_turn_end",
]
"""When a temporary move or control change ends.

turn_end: 「ターン終了時まで」; end_phase: 「エンドフェイズまで」「このターンのエンドフェイズに」;
next_turn_end_phase: 「次のターンのエンドフェイズ」; next_turn_end: 「次のターンの終了時」.
"""


class Token(IRModel):
    """「「X」（○族・○属性・★１・攻／守０）」 (ATK/DEF are the tag `token_stats`)."""

    name: str | None = None
    attribute: AttributeName | None = None
    race: RaceName | None = None
    level: int | None = None


Operation = Literal["increase", "decrease", "set", "halve", "double"]


class Action(IRModel):
    verb: Verb
    object: Subject = Field(default_factory=Subject)
    from_zones: list[Zone] = Field(default_factory=list)
    to_zone: Zone | None = None
    controller: Controller = "self"
    count: Count = Field(default_factory=Count)
    targets: bool = False
    optional: bool = False
    sequence: Literal["then", "also"] | None = None
    amount: int | None = Field(
        default=None, description="Level/ATK delta or value, number of cards drawn, damage, etc."
    )
    operation: Operation | None = Field(
        default=None,
        description=(
            "How `amount` applies to a level/ATK/DEF/LP value: 「３００アップ」 increase, "
            "「半分になる」 halve, 「３倍になる」 multiply (amount 3), "
            "「元々の攻撃力を入れ替える」 swap, "
            "「レベル１になる」 set."
        ),
    )
    condition: Condition | None = Field(
        default=None,
        description=(
            "This action happens only if the condition holds at resolution "
            "(「自分の墓地に罠カードが存在する場合、さらに〜」)."
        ),
    )
    position: Literal["attack", "defense", "face_down_defense", "face_up", "face_down"] | None = (
        Field(
            default=None,
            description="「守備表示で特殊召喚する」 → defense; 「裏側表示で除外する」 → face_down.",
        )
    )
    at: Until | None = Field(
        default=None,
        description=(
            "The action is done later, at this time: "
            "「このターンのエンドフェイズに、〜を手札に加える」 → end_phase; "
            "「この効果で特殊召喚したモンスターはエンドフェイズに除外される」 → end_phase."
        ),
    )
    ignore_summon_conditions: bool = Field(
        default=False, description="「召喚条件を無視して特殊召喚する」."
    )
    material_from: list[Zone] = Field(
        default_factory=list,
        description=(
            "Summon actions (fusion/synchro/xyz/link_summon): where the materials come from "
            "(「自分の手札・フィールドのモンスターを素材として」 → [hand, monster_zone])."
        ),
    )
    material_includes: Filter | None = Field(
        default=None,
        description=(
            "Summon actions: the materials must include such a card "
            "(「このカードを含む」 → {op: state, value: this_card})."
        ),
    )
    to_controller: Literal["self", "opponent", "owner"] | None = Field(
        default=None,
        description=(
            "Whose field (or hand/deck) the cards go to when it is not obvious: "
            "「自分か相手の墓地のモンスターを自分フィールドに特殊召喚する」 → self; "
            "「相手フィールドに特殊召喚する」 → opponent; 「持ち主の手札に戻す」 → owner."
        ),
    )
    deck_position: Literal["top", "bottom", "shuffle", "any_order_bottom"] | None = Field(
        default=None,
        description=(
            "return_to_deck: 「デッキの一番下に戻す」 bottom; "
            "「好きな順番でデッキの下に戻す」 any_order_bottom."
        ),
    )
    to_spot: Spot | None = Field(
        default=None, description="「このカードのリンク先となる自分のメインモンスターゾーンに」."
    )
    declares: Literal["name", "attribute", "race", "type", "level", "number"] | None = Field(
        default=None,
        description=(
            "verb declare: what is declared; what may be declared goes to `object.filter` "
            "(「「X」Lモンスターのカード名を宣言」), the range to `count` "
            "(「１から４までの任意のレベルを宣言」 → min 1, max 4)."
        ),
    )
    as_filter: Filter | None = Field(
        default=None,
        description=(
            "verb treat_as: what the object is treated as (「チューナーとして扱う」 → monster_type "
            "[tuner]; 「永続罠カード扱いとして」 → spell_trap_type [continuous] "
            "with card_type [trap])."
        ),
    )
    as_declared: Literal["attribute", "race", "level", "name", "type"] | None = Field(
        default=None,
        description=(
            "treat_as / change: it becomes the declared one (「宣言した属性になる」 → attribute)."
        ),
    )
    treated_as_summon: Literal["fusion", "synchro", "xyz", "link", "ritual", "pendulum"] | None = (
        Field(default=None, description="「S召喚扱いとして特殊召喚する」 → synchro.")
    )
    equip_to: Subject | None = Field(
        default=None,
        description=(
            "verb equip: the monster equipped with `object` "
            "(「このカードを装備魔法カード扱いで対象の自分のモンスターに装備する」 → object self, "
            "equip_to the target)."
        ),
    )
    alternatives: list[Action] = Field(
        default_factory=list,
        description=(
            "Other actions the player may do instead "
            "(「手札に加えるか特殊召喚する」 → add_to_hand with "
            "alternatives [special_summon]; 「手札かEXデッキに戻す」 → return_to_hand with "
            "alternatives [return_to_extra])."
        ),
    )
    token: Token | None = Field(default=None, description="verb token_summon: the token.")
    from_top: int | None = Field(
        default=None,
        ge=1,
        description="「デッキの上からカードを３枚」 → 3 (with from_zones [deck]).",
    )
    material_to: Zone | None = Field(
        default=None,
        description=(
            "Summon actions: where the materials go (「素材を除外して融合召喚する」 → banished)."
        ),
    )
    counter: str | None = Field(
        default=None,
        description="place_counter / remove_counter: the counter (「捕食カウンター」).",
    )
    phase: Literal["draw", "standby", "main1", "battle", "main2", "end"] | None = Field(
        default=None,
        description="verb skip_phase: which phase (「次の自分のドローフェイズをスキップ」).",
    )
    stat: Literal["atk", "def", "both"] | None = Field(
        default=None,
        description="change_atk_def: 「攻撃力」 atk, 「守備力」 def, 「攻撃力・守備力」 both.",
    )
    on_leave: Zone | None = Field(
        default=None,
        description=(
            "Where the moved cards go when they leave the field "
            "(「この効果で特殊召喚したモンスターは"
            "フィールドから離れた場合に除外される」 → banished; "
            "「デッキの一番下に戻る」 → deck)."
        ),
    )
    until: Until | None = Field(
        default=None,
        description=(
            "The move lasts until then and the card comes back (「エンドフェイズまで除外する」; "
            "take_control 「コントロールをエンドフェイズまで得る」 → end_phase, "
            "「次のターンのエンドフェイズに元々の持ち主に戻る」 → next_turn_end_phase)."
        ),
    )
    group_any_of: list[list[GroupConstraint]] = Field(
        default_factory=list,
        description=(
            "Constraints over the chosen objects as a set; one inner list must hold. "
            "「同じ属性で種族が異なるモンスター２体または同じ種族で属性が異なるモンスター２体」 → "
            "[[all_same attribute, all_different race], [all_same race, all_different attribute]]."
        ),
    )
    per: Quantity | None = Field(
        default=None,
        description=(
            "`amount` is multiplied by this quantity (「属性の種類×３００アップ」 → amount 300; "
            "「種族の種類の数だけドローする」 → amount 1)."
        ),
    )
    replaced_with: list[Action] = Field(
        default_factory=list,
        description=(
            "verb change_effect: what the changed effect does (「「１枚ドローする」にする」). "
            "`controller` inside is seen from this card's controller."
        ),
    )
    span: Span | None = None


class Choice(IRModel):
    """One ● option (or one attribute/condition-dependent branch)."""

    condition: Condition | None = None
    costs: list[Action] = Field(
        default_factory=list,
        description="Costs of this option only (「●〜を墓地へ送り、〜を対象として発動できる」).",
    )
    events: list[EventSpec] = Field(
        default_factory=list,
        description=(
            "When each option has its own trigger (「●モンスターを召喚する際」「●攻撃宣言時」)."
        ),
    )
    actions: list[Action] = Field(default_factory=list)
    restrictions: list[Restriction] = Field(
        default_factory=list, description="Restrictions that come only with this option."
    )
    lingering: list[Lingering] = Field(default_factory=list)
    frequency: Frequency | None = Field(
        default=None,
        description="Limit on choosing this option (「各効果は１ターンに１度ずつ選択できる」).",
    )
    span: Span | None = None


RestrictionAction = Literal[
    "special_summon",
    "normal_summon",
    "summon",
    "activate",
    "attack",
    "use_as_material",
    "add_to_hand",
    "target",
    "destroy",
    "banish",
    "release",
    "negate",
    "draw",
    "change_position",
    "conduct_battle_phase",
    "equip",
    "set",
    "direct_attack",
    "add_to_hand_except_draw",
]


class Restriction(IRModel):
    who: Literal["self", "opponent", "both"]
    kind: Literal["cannot", "only", "limit"] = Field(
        description="limit: at most `count` times (「〜の効果は１度しか発動できない」)."
    )
    action: RestrictionAction
    subject: Subject | None = Field(
        default=None,
        description=(
            "Specific cards that cannot be acted on/with, when they are not described by `filter`: "
            "「このカードは融合・X・L召喚の素材にできない」 → who both, action use_as_material, "
            "subject {ref: self}, material_for [fusion, xyz, link]; "
            "「この効果で特殊召喚したモンスターは〜」 → subject {ref: previous_object}."
        ),
    )
    material_for: list[Literal["fusion", "synchro", "xyz", "link", "ritual"]] = Field(
        default_factory=list, description="For action use_as_material: which summons ([] = any)."
    )
    filter: Filter | None = Field(
        default=None, description="Cards the restriction is about; for kind=only, the allowed ones."
    )
    from_zones: list[Zone] = Field(default_factory=list)
    count: int | None = Field(default=None, ge=1, description="For kind=limit.")
    on_event: EventSpec | None = Field(
        default=None,
        description=(
            "「その融合召喚の成功時に相手は効果を発動できない」 → action activate, on_event "
            "fusion_summoned (the lock is for the chain on that event)."
        ),
    )
    in_response_to: Subject | None = Field(
        default=None,
        description=(
            "Response lock: 「この(カードの)発動に対して〜を発動できない」 → ref=self; "
            "「〜の効果の発動に対して」 → ref=cards with a filter. "
            "Not for 「無効化されない」: that is a Protection (negation can still be chained)."
        ),
    )
    duration: Literal[
        "this_turn",
        "until_end_phase",
        "while_on_field",
        "while_condition",
        "next_turn_end",
        "this_chain",
        "turns",
        "permanent",
    ]
    condition: Condition | None = None
    span: Span | None = None


class Protection(IRModel):
    """「効果を受けない」「破壊されない」「対象にできない」 and similar."""

    subject: Subject = Field(default_factory=lambda: Subject(ref="self"))
    against: Literal[
        "effects",
        "destroy_by_battle",
        "destroy_by_effect",
        "destroy",
        "target_by_effect",
        "target_by_attack",
        "banish",
        "release",
        "negate_activation",
        "negate_effect",
        "battle_damage",
    ] = Field(
        description=(
            "negate_activation / negate_effect: 「発動は無効化されない」「効果は無効化されない」. "
            "The opponent may still chain a negating effect; it just has no result."
        )
    )
    by: Literal["self", "opponent", "any"] = "any"
    activated_only: bool = Field(default=False, description="「発動した効果」 only.")
    source_filter: Filter | None = Field(
        default=None,
        description="Effects of which cards it is about; for 「〜以外の」 wrap it in not.",
    )
    times: int | None = Field(default=None, ge=1, description="「１ターンに１度」 → 1.")
    conditions: list[Condition] = Field(
        default_factory=list,
        description=(
            "The protection applies only while these hold (「〜が存在する限り」「装備している間」)."
        ),
    )
    duration: Literal[
        "while_on_field",
        "this_turn",
        "next_turn_end",
        "while_condition",
        "permanent",
    ] = "while_on_field"
    span: Span | None = None


class Replacement(IRModel):
    """「〜場合、代わりに〜」: an event is replaced by another outcome."""

    subject: Subject
    instead_of: Literal[
        "sent_to_gy",
        "destroyed",
        "destroyed_by_battle",
        "destroyed_by_effect",
        "left_field",
        "cost",
    ] = Field(
        description=(
            "cost: 「〜のコストとしてデッキの上からカードを除外する場合、"
            "代わりにこのカードを除外できる」 "
            "(the cost actions go to `action`'s note or `subject`)."
        )
    )
    to_zone: Zone | None = Field(default=None, description="Where the cards go instead.")
    action: Action | None = Field(
        default=None, description="What is done instead (e.g. this card is sent to the GY)."
    )
    duration: Literal["while_on_field", "this_turn", "permanent"] = "while_on_field"
    optional: bool = False
    conditions: list[Condition] = Field(
        default_factory=list,
        description=(
            "The replacement applies only while these hold (「〜が魔法＆罠ゾーンに存在する場合」)."
        ),
    )
    span: Span | None = None


class Lingering(IRModel):
    """An effect created for the rest of a period (「このターン、〜する度に〜」)."""

    events: list[EventSpec] = Field(default_factory=list)
    actions: list[Action] = Field(default_factory=list)
    modifiers: list[Modifier] = Field(
        default_factory=list,
        description=(
            "Rule changes for the period "
            "(「このターン、EXデッキの「X」モンスターも融合素材にできる」)."
        ),
    )
    duration: Literal["this_turn", "until_end_phase", "next_turn_end"] = "this_turn"
    span: Span | None = None


class ActivationPermit(IRModel):
    """「このカードの発動は手札からもできる」「セットしたターンに発動する事もできる」."""

    where: Literal["hand", "set_turn"]
    conditions: list[Condition] = Field(default_factory=list)
    costs: list[Action] = Field(default_factory=list)
    span: Span | None = None


class Annotation(IRModel):
    """A typed tag: this part of the text is an expression of type `pattern` (no structure)."""

    pattern: str = Field(description="A tag name from the catalog (e.g. battle_timing_point).")
    span: Span | None = None


ModifierKind = Literal[
    "piercing",
    "direct_attack",
    "multiple_attacks",
    "attack_all",
    "must_attack",
    "damage_zero",
    "damage_halve",
    "damage_double",
    "damage_reflect",
    "unique_on_field",
    "unique_per_type",
    "extra_normal_summon",
    "quick_activation",
    "normal_draw_count",
    "extra_material_source",
]


class Modifier(IRModel):
    """A continuous change to game rules that is neither an action nor a restriction.

    Battle (`subject` is the monsters that gain it):
    - piercing 「貫通ダメージを与える」, direct_attack 「直接攻撃できる」,
      attack_all 「相手モンスター全てに１回ずつ攻撃できる」,
      multiple_attacks 「２回攻撃できる」 (`count`, or `per`; `attack_targets: monsters`
      for 「モンスターに２回攻撃できる」),
      must_attack 「攻撃可能な場合は攻撃しなければならない」.

    Damage: damage_zero / damage_halve / damage_double / damage_reflect — damage `damage_to`
    takes (`damage_type` battle / effect / any) becomes 0, half, double, or goes to the other
    player. `subject` limits the monsters whose battles it is about (「このカードの戦闘で」).

    Field: unique_on_field 「自分フィールドに表側表示で１枚しか存在できない」 (subject self,
    `count`); unique_per_type 「〜はそれぞれ１体しか表側表示で存在できない」 (`property`).

    Other:
    - extra_normal_summon 「通常召喚に加えて１度だけ、〜を召喚できる」: `subject` filter is what
      may be summoned, `count` the times.
    - quick_activation 「〜が発動する効果は、相手ターンでも発動できる効果になる」: `subject` is
      the cards whose effects gain it.
    - normal_draw_count 「通常のドローの枚数は〜になる」: `count` or `per`.
    - extra_material_source 「このカードをL素材とする場合、相手フィールドの〜も素材にできる」:
      `material`.
    """

    kind: ModifierKind
    subject: Subject = Field(default_factory=lambda: Subject(ref="self"))
    count: int | None = Field(default=None, ge=1)
    per: Quantity | None = None
    attack_targets: Literal["monsters", "any"] | None = None
    damage_to: Literal["self", "opponent", "both"] | None = None
    damage_type: Literal["battle", "effect", "any"] | None = None
    property: Literal["name", "attribute", "race", "type", "level"] | None = None
    material: MaterialSource | None = None
    to_spot: Spot | None = Field(
        default=None,
        description="extra_normal_summon 「このカードのリンク先となる〜に」 → this_link_zone.",
    )
    conditions: list[Condition] = Field(default_factory=list)
    duration: Literal[
        "while_on_field",
        "this_turn",
        "until_end_phase",
        "next_turn_end",
        "while_condition",
        "permanent",
    ] = "while_on_field"
    span: Span | None = None


class Grant(IRModel):
    """「〜によって以下の効果を得る」「〜は以下の効果を得る」: effects given to `recipient`.

    One Grant per ● (or per threshold): `condition` is when it applies (「２体以上」 → quantity
    linked_monsters, count min 2), `effects` are the granted effects with labels such as "1.1",
    "1.2" (each with its own kind, frequency, events, ...).
    """

    recipient: Subject = Field(default_factory=lambda: Subject(ref="self"))
    condition: Condition | None = None
    effects: list[Effect] = Field(default_factory=list)
    duration: Literal["while_on_field", "this_turn", "while_condition", "permanent"] = (
        "while_on_field"
    )
    span: Span | None = None


class Effect(IRModel):
    label: str = Field(description='"1", "2", ... for ①②; "P1" for pendulum effects; "0" if none.')
    kind: Literal["ignition", "trigger", "quick", "continuous", "rule"]
    zones: list[Zone] = Field(default_factory=list)
    on_card_activation: bool = Field(
        default=False,
        description=(
            "「このカードの発動時の効果処理として」: the effect resolves as the card's activation "
            "(it can be negated with the card's activation)."
        ),
    )
    mandatory: bool | None = Field(
        default=None,
        description=(
            "Trigger effects: true for 「〜発動する」 (forced), false for 「〜発動できる」."
        ),
    )
    frequencies: list[Frequency] = Field(
        default_factory=list,
        description=(
            "Every limit that applies, e.g. 「このカード名の①は１ターンに１度」 and "
            "「表側表示で存在する限り１度だけ」 → name_per_turn and while_face_up_once."
        ),
    )
    timing: Timing | None = None
    events: list[EventSpec] = Field(default_factory=list)
    conditions: list[Condition] = Field(default_factory=list)
    costs: list[Action] = Field(default_factory=list)
    actions: list[Action] = Field(default_factory=list)
    choices: list[Choice] = Field(default_factory=list)
    restrictions: list[Restriction] = Field(default_factory=list)
    protections: list[Protection] = Field(default_factory=list)
    replacements: list[Replacement] = Field(default_factory=list)
    lingering: list[Lingering] = Field(default_factory=list)
    modifiers: list[Modifier] = Field(default_factory=list)
    grants: list[Grant] = Field(default_factory=list)
    annotations: list[Annotation] = Field(
        default_factory=list,
        description=(
            "Typed tags for details the fields do not hold (spec FR-052): only tag names from the "
            "list in the instructions, each with the span it covers. Not a free-text note."
        ),
    )
    span: Span | None = None

    @model_validator(mode="before")
    @classmethod
    def _upgrade_v1(cls, data: Any) -> Any:
        """IR v1 had a single ``frequency``; read it as ``frequencies``."""
        if isinstance(data, dict) and "frequency" in data:
            data = dict(data)
            old = data.pop("frequency")
            if old is not None and "frequencies" not in data:
                data["frequencies"] = [old]
        return data


def effect_events(effect: Effect) -> list[EventSpec]:
    """Triggers of the effect, including those of its ● options."""
    return [*effect.events, *(ev for choice in effect.choices for ev in choice.events)]


def iter_effects(effects: list[Effect]) -> Iterator[Effect]:
    """Effects and, depth first, the effects they grant."""
    for effect in effects:
        yield effect
        for grant in effect.grants:
            yield from iter_effects(grant.effects)


# ---------------------------------------------------------------- summoning


class MaterialSlot(IRModel):
    filter: Filter | None = None
    count: Count = Field(default_factory=Count)


class GroupConstraint(IRModel):
    kind: Literal["contains", "all_different", "all_same", "levels_differ", "level_sum"] = Field(
        description=(
            "level_sum: the levels of the materials / released cards add up to the level of the "
            "summoned monster (`compare` equal 「合計が同じになるように」, "
            "at_least 「以上になるように」)."
        )
    )
    compare: Literal["equal", "at_least"] | None = Field(
        default=None, description="kind level_sum: equal or at least the summoned level."
    )
    property: Literal["name", "attribute", "race", "level", "type"] | None = None
    filter: Filter | None = None
    count: int | None = Field(default=None, ge=1)
    zone: Zone | None = Field(
        default=None,
        description=(
            "contains: materials taken from this place (「手札と自分フィールドから１体ずつ」)."
        ),
    )


class MaterialSource(IRModel):
    """Extra place material may come from (手札のこのカードもS素材にできる)."""

    zone: Zone
    owner: Literal["self", "opponent"] = "self"
    subject: Literal["self", "cards"] = "self"
    filter: Filter | None = None
    applies_when: Filter | None = Field(
        default=None, description="Only when summoning a monster matching this filter."
    )
    count: int | None = Field(
        default=None, ge=1, description="At most this many from here (「手札のモンスター１体も」)."
    )


class MaterialSpec(IRModel):
    method: Literal["fusion", "synchro", "xyz", "link", "ritual"]
    min: int | None = Field(default=None, ge=1)
    max: int | None = Field(default=None, ge=1)
    slots: list[MaterialSlot] = Field(default_factory=list)
    group: list[GroupConstraint] = Field(default_factory=list)
    extra_sources: list[MaterialSource] = Field(default_factory=list)
    only_from_zones: list[Zone] = Field(
        default_factory=list,
        description="「フィールドの〜を素材として」: materials only from these.",
    )
    treat_as_tuner: Filter | None = None
    span: Span | None = None

    @model_validator(mode="after")
    def _check_range(self) -> MaterialSpec:
        if self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError("MaterialSpec.min must not exceed MaterialSpec.max")
        return self


class Procedure(IRModel):
    """A special summon procedure that is not a material-based summon."""

    method: Literal[
        "special_summon", "xyz_overlay", "normal_summon_without_tribute", "tribute_summon"
    ] = Field(
        default="special_summon",
        description=(
            "xyz_overlay: 「自分フィールドの〜の上に重ねてX召喚する事もできる」; "
            "normal_summon_without_tribute: 「リリースなしで召喚できる」; "
            "tribute_summon: a special tribute (「３体をリリースして召喚」, "
            "「相手フィールドのモンスターをリリースして」) with the "
            "tributes in `costs`."
        ),
    )
    overlay_on: Filter | None = Field(default=None, description="For xyz_overlay.")
    position: Literal["attack", "defense", "face_up"] | None = None
    to_field: Literal["self", "opponent", "tributes_controller"] = Field(
        default="self",
        description=(
            "tributes_controller: summoned to the field of the player whose monsters were tributed."
        ),
    )
    control_until: Until | None = Field(
        default=None,
        description=(
            "Control of the summoned card returns to its owner then "
            "(「召喚したこのカードのコントロールは次のターンのエンドフェイズに元々の持ち主に戻る」)."
        ),
    )
    from_zones: list[Zone] = Field(default_factory=list)
    costs: list[Action] = Field(default_factory=list)
    conditions: list[Condition] = Field(default_factory=list)
    frequency: Frequency | None = None
    span: Span | None = None


class SummonSpec(IRModel):
    normal_summonable: bool = True
    special_summonable: bool = True
    """False for 「このカードは特殊召喚できない」."""
    special_only_by: list[str] = Field(default_factory=list)
    once_per_turn: bool = False
    """「自分は「このカード名」を１ターンに１度しか特殊召喚できない」."""
    materials: MaterialSpec | None = None
    alt_procedures: list[Procedure] = Field(default_factory=list)
    span: Span | None = None


# ---------------------------------------------------------------- card level


class ArchetypeLink(IRModel):
    name: str
    relation: Literal["name_contains", "treated_as", "text_reference"]


class NameAlias(IRModel):
    name: str
    zones: list[Zone] = Field(default_factory=list)


class Unsupported(IRModel):
    note: str
    span: Span | None = None


class CardBody(IRModel):
    """Fields the language model produces for one card."""

    @model_validator(mode="before")
    @classmethod
    def _upgrade(cls, data: Any) -> Any:
        return upgrade_document(data) if isinstance(data, dict) else data

    cid: int
    summon: SummonSpec = Field(default_factory=SummonSpec)
    archetypes: list[ArchetypeLink] = Field(default_factory=list)
    name_aliases: list[NameAlias] = Field(default_factory=list)
    effects: list[Effect] = Field(default_factory=list)
    activation_permits: list[ActivationPermit] = Field(default_factory=list)
    unsupported: list[Unsupported] = Field(default_factory=list)


# ---------------------------------------------------------------- reading older versions

_BATTLE_EVENTS = {
    "damage_step_start",
    "before_damage_calculation",
    "damage_calculation",
    "after_damage_calculation",
    "damage_step_end",
    "battle_phase_end",
}
_QUANTITY_DETAILS = {
    "distinct_types",
    "own_attributes",
    "total_atk",
    "total_original_atk",
    "total_level",
    "max_original_atk",
    "lp_difference",
    "damage",
}
_TAG_KEYS = {
    # key: (tag, the dict is recognised by this key it has, or by "parent:<key it is under>")
    "chooser": ("chooser", "verb"),
    "random": ("random", "verb"),
    "original": ("original_value", "verb"),
    "phase_moment": ("phase_moment", "parent:timing"),
    "excluding": ("event_excluding", "event"),
    "turns": ("duration_counted_in_turns", "who"),
    "turns_of": ("duration_counted_in_turns", "who"),
    "offset": ("count_detail", "of"),
    "divide_by": ("count_detail", "of"),
    "values": ("count_detail", "parent:count"),
    "atk": ("token_stats", "parent:token"),
    "defense": ("token_stats", "parent:token"),
}
_REMOVED_VERBS = {"look": "look", "copy_effects": "copy_effects", "move_zone": "zone_spot"}
_REMOVED_STATES = {"set_before_setters_next_turn", "activated_from_set"}


def upgrade_document(data: dict[str, Any]) -> dict[str, Any]:
    """Read an IR v2 document as v3: removed fields become tags, notes become unsupported.

    The tags carry the span of the element they came from. Documents already in v3 pass through.
    """
    data = copy.deepcopy(data)
    unsupported: list[Any] = data.setdefault("unsupported", [])
    for effect in data.get("effects") or []:
        _upgrade_effect(effect, unsupported)

    def outside(name: str, span: Any) -> None:
        # Outside an effect there is no place for a tag: keep it visible as unsupported.
        unsupported.append({"note": f"{name} (outside an effect)", "span": span})

    for key in ("summon", "activation_permits"):
        if key in data:
            _upgrade_node(data[key], None, outside, unsupported, key)
    return data


def _upgrade_effect(effect: dict[str, Any], unsupported: list[Any]) -> None:
    tags: list[dict[str, Any]] = effect.setdefault("annotations", [])

    def tag(name: str, span: Any) -> None:
        tags.append({"pattern": name, "span": span})

    if effect.get("activator") not in (None, "controller"):
        tag("activator", effect.get("span"))
    effect.pop("activator", None)
    if effect.get("choice_mode") not in (None, "one"):
        tag("choice_mode", effect.get("span"))
    effect.pop("choice_mode", None)
    kept = []
    for f in effect.get("frequencies") or []:
        if isinstance(f, dict) and f.get("scope") in ("per_phase", "per_attack"):
            tag(f"frequency_{f['scope']}", effect.get("span"))
        else:
            kept.append(f)
    if "frequencies" in effect:
        effect["frequencies"] = kept
    for grant in effect.get("grants") or []:
        for inner in grant.get("effects") or []:
            _upgrade_effect(inner, unsupported)
    _upgrade_node(
        {k: v for k, v in effect.items() if k not in ("grants", "annotations")},
        effect.get("span"),
        tag,
        unsupported,
    )


def _upgrade_node(
    node: Any, span: Any, tag: Any, unsupported: list[Any], parent: str | None = None
) -> None:
    if isinstance(node, list):
        for item in list(node):
            if isinstance(item, dict) and item.get("verb") in _REMOVED_VERBS:
                tag(_REMOVED_VERBS[item["verb"]], item.get("span") or span)
                node.remove(item)
            elif (
                isinstance(item, dict)
                and item.get("who")
                and item.get("action")
                in (
                    "declare",
                    "select",
                )
            ):
                tag("repeat_lock", item.get("span") or span)
                node.remove(item)
            else:
                _upgrade_node(item, span, tag, unsupported, parent)
        return
    if not isinstance(node, dict):
        return
    here = node.get("span") or span
    if "verb" in node and node.get("note"):
        unsupported.append({"note": str(node["note"]), "span": node.get("span")})
    if "verb" in node:
        node.pop("note", None)
    for key, (name, marker) in _TAG_KEYS.items():
        found = parent == marker[7:] if marker.startswith("parent:") else marker in node
        if key in node and found:
            value = node.pop(key)
            empty = value is None or value is False or value == []
            if not empty and not (key == "offset" and value == 0):
                tag(name, here)
    if node.get("operation") in ("multiply", "swap"):
        tag(f"stat_{node.pop('operation')}", here)
    if isinstance(node.get("event"), str) and node["event"] in _BATTLE_EVENTS:
        node["event"] = "battle_timing"
        tag("battle_timing_point", here)
    if node.get("ref") == "battling":
        node["ref"] = "cards"
        tag("battle_scope", here)
    if "against" in node and node.get("duration") in ("this_battle", "this_damage_calculation"):
        node["duration"] = "this_turn"
        tag("battle_scope", here)
    if isinstance(node.get("of"), str) and node["of"] in _QUANTITY_DETAILS:
        node["of"] = "cards"
        tag("quantity_detail", here)
    for key in ("spot", "to_spot"):
        if node.get(key) not in (None, "this_link_zone"):
            node.pop(key)
            tag("zone_spot", here)
    if (
        node.get("op") == "state"
        and isinstance(node.get("value"), str)
        and node["value"] in _REMOVED_STATES
    ):
        node.clear()
        node.update({"op": "unknown", "note": "set_timing"})
        tag("set_timing", here)
    for key, value in list(node.items()):
        if key != "span":
            _upgrade_node(value, here, tag, unsupported, key)


class CardEffectIR(CardBody):
    """The stored document for one card."""

    ir_version: int = IR_VERSION
    source_hash: str


class ExtractionOutput(IRModel):
    """Top-level object the language model returns for a batch."""

    cards: list[CardBody]


for _model in (
    FAnd,
    FOr,
    FNot,
    Count,
    Subject,
    Quantity,
    Condition,
    Timing,
    EventSpec,
    Action,
    Token,
    Choice,
    Restriction,
    Lingering,
    Annotation,
    Modifier,
    Grant,
    Effect,
):
    _model.model_rebuild()

# Keep the Literal lists aligned with the master tables of 001.
assert set(get_args(AttributeName)) == set(masters.ATTRIBUTES)
assert set(get_args(RaceName)) == set(masters.SPECIES)


# ---------------------------------------------------------------- JSON Schema


def _to_any_of(node: Any) -> Any:
    """Rewrite pydantic's ``oneOf`` + ``discriminator`` into plain ``anyOf``."""
    if isinstance(node, dict):
        out: dict[str, Any] = {}
        for key, value in node.items():
            if key == "discriminator":
                continue
            out["anyOf" if key == "oneOf" else key] = _to_any_of(value)
        return out
    if isinstance(node, list):
        return [_to_any_of(item) for item in node]
    return node


def json_schema(model: type[BaseModel] = ExtractionOutput) -> dict[str, Any]:
    """Return a JSON Schema usable with ``claude -p --json-schema``."""
    return cast(dict[str, Any], _to_any_of(copy.deepcopy(model.model_json_schema())))
