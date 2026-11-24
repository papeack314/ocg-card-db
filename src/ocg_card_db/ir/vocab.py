"""Controlled vocabulary of the Effect IR: zones, verbs and trigger events.

Identifiers are English; ``label()`` maps them to Japanese display names.
Events form a DAG: a child event happening implies each ancestor event happened.
"""

from collections.abc import Iterator, Mapping
from enum import StrEnum
from functools import cache


class Zone(StrEnum):
    HAND = "hand"
    DECK = "deck"
    EXTRA_DECK = "extra_deck"
    FIELD = "field"
    MONSTER_ZONE = "monster_zone"
    SPELL_TRAP_ZONE = "spell_trap_zone"
    FIELD_ZONE = "field_zone"
    PENDULUM_ZONE = "pendulum_zone"
    GY = "gy"
    BANISHED = "banished"
    XYZ_MATERIAL = "xyz_material"


# Zones that are part of the field. ``Zone.FIELD`` matches any of them.
FIELD_ZONES: frozenset[Zone] = frozenset(
    {
        Zone.FIELD,
        Zone.MONSTER_ZONE,
        Zone.SPELL_TRAP_ZONE,
        Zone.FIELD_ZONE,
        Zone.PENDULUM_ZONE,
    }
)


def zones_overlap(a: Zone, b: Zone) -> bool:
    """True if a card in zone ``a`` can also be described as being in zone ``b``."""
    if a == b:
        return True
    if Zone.FIELD in (a, b):
        return a in FIELD_ZONES and b in FIELD_ZONES
    return False


class Verb(StrEnum):
    SPECIAL_SUMMON = "special_summon"
    NORMAL_SUMMON = "normal_summon"
    SEND_TO_GY = "send_to_gy"
    BANISH = "banish"
    ADD_TO_HAND = "add_to_hand"
    RETURN_TO_HAND = "return_to_hand"
    RETURN_TO_DECK = "return_to_deck"
    RETURN_TO_EXTRA = "return_to_extra"
    DRAW = "draw"
    DISCARD = "discard"
    DESTROY = "destroy"
    EQUIP = "equip"
    NEGATE_ACTIVATION = "negate_activation"
    NEGATE_EFFECT = "negate_effect"
    CHANGE_LEVEL = "change_level"
    CHANGE_ATK_DEF = "change_atk_def"
    CHANGE_POSITION = "change_position"
    TAKE_CONTROL = "take_control"
    PLACE = "place"
    SET = "set"
    ATTACH_MATERIAL = "attach_material"
    DETACH_MATERIAL = "detach_material"
    FUSION_SUMMON = "fusion_summon"
    SYNCHRO_SUMMON = "synchro_summon"
    XYZ_SUMMON = "xyz_summon"
    LINK_SUMMON = "link_summon"
    REVEAL = "reveal"
    MILL = "mill"
    RELEASE = "release"
    GAIN_LP = "gain_lp"
    DAMAGE = "damage"
    TOKEN_SUMMON = "token_summon"
    TREAT_AS = "treat_as"
    CHANGE_EFFECT = "change_effect"
    PAY_LP = "pay_lp"
    DECLARE = "declare"
    NEGATE_ATTACK = "negate_attack"
    NEGATE_SUMMON = "negate_summon"
    END_BATTLE_PHASE = "end_battle_phase"
    SKIP_PHASE = "skip_phase"
    PLACE_COUNTER = "place_counter"
    REMOVE_COUNTER = "remove_counter"
    MOVE_ZONE = "move_zone"
    LOOK = "look"
    COPY_EFFECTS = "copy_effects"
    OTHER = "other"


class EventType(StrEnum):
    SUMMONED_OR_SPECIAL_SUMMONED = "summoned_or_special_summoned"
    NORMAL_SUMMONED = "normal_summoned"
    FLIP_SUMMONED = "flip_summoned"
    SPECIAL_SUMMONED = "special_summoned"
    FUSION_SUMMONED = "fusion_summoned"
    SYNCHRO_SUMMONED = "synchro_summoned"
    XYZ_SUMMONED = "xyz_summoned"
    LINK_SUMMONED = "link_summoned"
    RITUAL_SUMMONED = "ritual_summoned"
    PENDULUM_SUMMONED = "pendulum_summoned"
    ADDED_TO_HAND = "added_to_hand"
    DRAWN = "drawn"
    ADDED_TO_HAND_EXCEPT_DRAW = "added_to_hand_except_draw"
    SEARCHED = "searched"
    RETURNED_TO_HAND = "returned_to_hand"
    SENT_TO_GY = "sent_to_gy"
    SENT_TO_GY_AS_MATERIAL = "sent_to_gy_as_material"
    SENT_TO_GY_AS_COST = "sent_to_gy_as_cost"
    DESTROYED_AND_SENT_TO_GY = "destroyed_and_sent_to_gy"
    DESTROYED = "destroyed"
    BANISHED = "banished"
    LEFT_FIELD = "left_field"
    RELEASED = "released"
    ADDED_TO_EXTRA_DECK = "added_to_extra_deck"
    LEFT_DECK = "left_deck"
    EFFECT_ACTIVATED = "effect_activated"
    EFFECT_RESOLVING = "effect_resolving"
    ATTACK_DECLARED = "attack_declared"
    BATTLE_DAMAGE = "battle_damage"
    DAMAGE_STEP_START = "damage_step_start"
    BEFORE_DAMAGE_CALCULATION = "before_damage_calculation"
    DAMAGE_CALCULATION = "damage_calculation"
    AFTER_DAMAGE_CALCULATION = "after_damage_calculation"
    DAMAGE_STEP_END = "damage_step_end"
    BATTLE_PHASE_END = "battle_phase_end"
    SUMMONING = "summoning"
    PHASE = "phase"


EVENT_PARENTS: Mapping[EventType, tuple[EventType, ...]] = {
    EventType.NORMAL_SUMMONED: (EventType.SUMMONED_OR_SPECIAL_SUMMONED,),
    EventType.FLIP_SUMMONED: (EventType.SUMMONED_OR_SPECIAL_SUMMONED,),
    EventType.SPECIAL_SUMMONED: (EventType.SUMMONED_OR_SPECIAL_SUMMONED,),
    EventType.FUSION_SUMMONED: (EventType.SPECIAL_SUMMONED,),
    EventType.SYNCHRO_SUMMONED: (EventType.SPECIAL_SUMMONED,),
    EventType.XYZ_SUMMONED: (EventType.SPECIAL_SUMMONED,),
    EventType.LINK_SUMMONED: (EventType.SPECIAL_SUMMONED,),
    EventType.RITUAL_SUMMONED: (EventType.SPECIAL_SUMMONED,),
    EventType.PENDULUM_SUMMONED: (EventType.SPECIAL_SUMMONED,),
    EventType.DRAWN: (EventType.ADDED_TO_HAND,),
    EventType.ADDED_TO_HAND_EXCEPT_DRAW: (EventType.ADDED_TO_HAND,),
    EventType.SEARCHED: (EventType.ADDED_TO_HAND_EXCEPT_DRAW, EventType.LEFT_DECK),
    EventType.RETURNED_TO_HAND: (EventType.ADDED_TO_HAND_EXCEPT_DRAW,),
    EventType.SENT_TO_GY_AS_MATERIAL: (EventType.SENT_TO_GY,),
    EventType.SENT_TO_GY_AS_COST: (EventType.SENT_TO_GY,),
    EventType.DESTROYED_AND_SENT_TO_GY: (EventType.SENT_TO_GY, EventType.DESTROYED),
}


@cache
def ancestors(event: EventType) -> frozenset[EventType]:
    """Return every ancestor of ``event`` (not including itself)."""
    found: set[EventType] = set()
    for parent in EVENT_PARENTS.get(event, ()):
        found.add(parent)
        found |= ancestors(parent)
    return frozenset(found)


def is_subevent(child: EventType, ancestor: EventType) -> bool:
    """True if ``child`` is ``ancestor`` or one of its descendants."""
    return child == ancestor or ancestor in ancestors(child)


def parent_pairs() -> Iterator[tuple[EventType, EventType]]:
    """Yield (event, parent) pairs for storing the hierarchy in the database."""
    for event, parents in EVENT_PARENTS.items():
        for parent in parents:
            yield event, parent


ZONE_LABELS: Mapping[Zone, str] = {
    Zone.HAND: "手札",
    Zone.DECK: "デッキ",
    Zone.EXTRA_DECK: "EXデッキ",
    Zone.FIELD: "フィールド",
    Zone.MONSTER_ZONE: "モンスターゾーン",
    Zone.SPELL_TRAP_ZONE: "魔法＆罠ゾーン",
    Zone.FIELD_ZONE: "フィールドゾーン",
    Zone.PENDULUM_ZONE: "Pゾーン",
    Zone.GY: "墓地",
    Zone.BANISHED: "除外",
    Zone.XYZ_MATERIAL: "X素材",
}

VERB_LABELS: Mapping[Verb, str] = {
    Verb.SPECIAL_SUMMON: "特殊召喚する",
    Verb.NORMAL_SUMMON: "召喚する",
    Verb.SEND_TO_GY: "墓地へ送る",
    Verb.BANISH: "除外する",
    Verb.ADD_TO_HAND: "手札に加える",
    Verb.RETURN_TO_HAND: "手札に戻す",
    Verb.RETURN_TO_DECK: "デッキに戻す",
    Verb.RETURN_TO_EXTRA: "EXデッキに戻す",
    Verb.DRAW: "ドローする",
    Verb.DISCARD: "手札を捨てる",
    Verb.DESTROY: "破壊する",
    Verb.EQUIP: "装備する",
    Verb.NEGATE_ACTIVATION: "発動を無効にする",
    Verb.NEGATE_EFFECT: "効果を無効にする",
    Verb.CHANGE_LEVEL: "レベルを変更する",
    Verb.CHANGE_ATK_DEF: "攻撃力・守備力を変更する",
    Verb.CHANGE_POSITION: "表示形式を変更する",
    Verb.TAKE_CONTROL: "コントロールを得る",
    Verb.PLACE: "置く",
    Verb.SET: "セットする",
    Verb.ATTACH_MATERIAL: "X素材にする",
    Verb.DETACH_MATERIAL: "X素材を取り除く",
    Verb.FUSION_SUMMON: "融合召喚する",
    Verb.SYNCHRO_SUMMON: "S召喚する",
    Verb.XYZ_SUMMON: "X召喚する",
    Verb.LINK_SUMMON: "L召喚する",
    Verb.REVEAL: "相手に見せる",
    Verb.MILL: "デッキの上から墓地へ送る",
    Verb.RELEASE: "リリースする",
    Verb.GAIN_LP: "LPを回復する",
    Verb.DAMAGE: "ダメージを与える",
    Verb.TOKEN_SUMMON: "トークンを特殊召喚する",
    Verb.TREAT_AS: "〜として扱う",
    Verb.CHANGE_EFFECT: "効果を〜にする",
    Verb.PAY_LP: "LPを払う",
    Verb.DECLARE: "宣言する",
    Verb.NEGATE_ATTACK: "攻撃を無効にする",
    Verb.NEGATE_SUMMON: "召喚を無効にする",
    Verb.END_BATTLE_PHASE: "バトルフェイズを終了する",
    Verb.SKIP_PHASE: "フェイズをスキップする",
    Verb.PLACE_COUNTER: "カウンターを置く",
    Verb.REMOVE_COUNTER: "カウンターを取り除く",
    Verb.MOVE_ZONE: "ゾーンを移動する",
    Verb.LOOK: "確認する",
    Verb.COPY_EFFECTS: "カード名と効果を得る",
    Verb.OTHER: "その他",
}

EVENT_LABELS: Mapping[EventType, str] = {
    EventType.SUMMONED_OR_SPECIAL_SUMMONED: "召喚・特殊召喚した",
    EventType.NORMAL_SUMMONED: "召喚した",
    EventType.FLIP_SUMMONED: "反転召喚した",
    EventType.SPECIAL_SUMMONED: "特殊召喚した",
    EventType.FUSION_SUMMONED: "融合召喚した",
    EventType.SYNCHRO_SUMMONED: "S召喚した",
    EventType.XYZ_SUMMONED: "X召喚した",
    EventType.LINK_SUMMONED: "L召喚した",
    EventType.RITUAL_SUMMONED: "儀式召喚した",
    EventType.PENDULUM_SUMMONED: "P召喚した",
    EventType.ADDED_TO_HAND: "手札に加わった",
    EventType.DRAWN: "ドローした",
    EventType.ADDED_TO_HAND_EXCEPT_DRAW: "ドロー以外の方法で手札に加わった",
    EventType.SEARCHED: "デッキから手札に加わった",
    EventType.RETURNED_TO_HAND: "フィールドから手札に戻った",
    EventType.SENT_TO_GY: "墓地へ送られた",
    EventType.SENT_TO_GY_AS_MATERIAL: "素材として墓地へ送られた",
    EventType.SENT_TO_GY_AS_COST: "コストとして墓地へ送られた",
    EventType.DESTROYED_AND_SENT_TO_GY: "破壊され墓地へ送られた",
    EventType.DESTROYED: "破壊された",
    EventType.BANISHED: "除外された",
    EventType.LEFT_FIELD: "フィールドから離れた",
    EventType.RELEASED: "リリースされた",
    EventType.ADDED_TO_EXTRA_DECK: "EXデッキに加わった",
    EventType.LEFT_DECK: "デッキから離れた",
    EventType.EFFECT_ACTIVATED: "効果が発動した",
    EventType.EFFECT_RESOLVING: "効果の処理時",
    EventType.ATTACK_DECLARED: "攻撃宣言した",
    EventType.BATTLE_DAMAGE: "戦闘ダメージを与えた・受けた",
    EventType.DAMAGE_STEP_START: "ダメージステップ開始時",
    EventType.BEFORE_DAMAGE_CALCULATION: "ダメージ計算前",
    EventType.DAMAGE_CALCULATION: "ダメージ計算時",
    EventType.AFTER_DAMAGE_CALCULATION: "ダメージ計算後",
    EventType.DAMAGE_STEP_END: "ダメージステップ終了時",
    EventType.BATTLE_PHASE_END: "バトルフェイズ終了時",
    EventType.SUMMONING: "召喚・特殊召喚する際",
    EventType.PHASE: "フェイズになった",
}


def label(member: Zone | Verb | EventType) -> str:
    """Return the Japanese display name of a vocabulary member."""
    if isinstance(member, Zone):
        return ZONE_LABELS[member]
    if isinstance(member, Verb):
        return VERB_LABELS[member]
    return EVENT_LABELS[member]
