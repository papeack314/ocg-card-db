"""``ir show``: a card's effect IR in readable Japanese (a tool for LLM agents and people).

The output follows the IR, not the card text: what an agent reads here is what search and
matching use. ``--text`` adds the card text for comparison.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from ocg_card_db.ir.query import IRIndex
from ocg_card_db.ir.repository import IRRepository
from ocg_card_db.ir.vocab import EventType, Verb, Zone, label

D = dict[str, Any]

KIND = {
    "ignition": "起動効果",
    "trigger": "誘発効果",
    "quick": "誘発即時効果",
    "continuous": "永続効果",
    "rule": "ルール効果",
}
FREQ = {
    "name_per_turn": "名称ターン1",
    "card_per_turn": "1ターンに1度",
    "per_duel": "デュエル中1度",
    "per_chain": "同一チェーン上で1度",
    "while_face_up_once": "表側表示で1度だけ",
}
CTRL = {"self": "自分", "opponent": "相手", "either": "自分・相手", "owner": "持ち主"}
REF = {
    "self": "このカード",
    "triggering_card": "そのカード",
    "triggering_effect": "その効果",
    "previous_object": "前の処理のカード",
    "handled_by_this": "このカードの効果で扱ったカード",
    "player": "プレイヤー",
    "effects": "効果",
}
SELF: D = {"ref": "self"}
TURN = {"own": "自分ターン", "opponent": "相手ターン", "either": "自分・相手ターン"}
STAT = {
    "level": "レベル",
    "rank": "ランク",
    "link": "リンク",
    "atk": "攻撃力",
    "def": "守備力",
    "pendulum_scale": "Pスケール",
}


def _zones(zs: list[str]) -> str:
    return "・".join(label(Zone(z)) for z in zs)


def flt(f: D | None) -> str:
    if f is None:
        return ""
    op = f["op"]
    if op in ("and", "or"):
        joiner = " かつ " if op == "and" else " または "
        return joiner.join(f"({flt(a)})" for a in f["args"])
    if op == "not":
        return f"{flt(f['arg'])} 以外"
    if op in STAT:
        lo, hi = f.get("min"), f.get("max")
        rng = f"{lo}" if lo == hi and lo is not None else f"{lo or ''}〜{hi or ''}"
        return f"{'元々の' if f.get('original') else ''}{STAT[op]} {rng}"
    if "values" in f:
        return f"{op}: {'・'.join(map(str, f['values']))}"
    if op == "archetype":
        return f"「{f['name']}」カード"
    if op == "name":
        return f"《{f['name']}》"
    if op == "name_mentions":
        return f"《{f['name']}》のカード名が記されたカード"
    if op == "state":
        return f"状態: {f['value']}"
    if op in ("same_as", "different_from"):
        return f"{f['property']} が{'同じ' if op == 'same_as' else '異なる'} ({f['ref']})"
    return f"[{op}] {f.get('note', '')}".strip()


def subj(s: D | None) -> str:
    if not s:
        return ""
    parts = [REF.get(s.get("ref", "cards"), "")]
    if s.get("controller"):
        parts.append(CTRL[s["controller"]] + "の")
    if s.get("zones"):
        parts.append(_zones(s["zones"]) + "の")
    if s.get("filter"):
        parts.append(flt(s["filter"]))
    if s.get("includes_any"):
        parts.append("[次の処理を含む: " + " / ".join(act(a) for a in s["includes_any"]) + "]")
    return " ".join(p for p in parts if p)


def cnt(c: D | int | None) -> str:
    if not c:
        return ""
    if isinstance(c, int):  # some fields hold a plain number
        return f"{c}枚"
    lo, hi = c.get("min", 1), c.get("max", 1)
    per = f" (上限は {c['per']['of']})" if c.get("per") else ""
    if lo == hi:
        return f"{lo}枚{per}" if lo != 1 or per else ""
    return f"{lo}〜{hi if hi is not None else ''}枚{per}"


def cond(c: D) -> str:
    if c.get("kind") == "any_of":
        inner = " または ".join(f"({cond(x)})" for x in c.get("any_of", []))
        return f"いずれか: {inner}" + (" (でなければ)" if c.get("negate") else "")
    s = str(c["kind"])
    if c.get("event"):
        ev = c["event"]
        s += f" ({label(EventType(ev['event']))} 〈{subj(ev.get('subject'))}〉)"
    if c.get("subject"):
        s += f": {subj(c['subject'])}"
    if c.get("quantity"):
        s += f" 数={c['quantity']['of']}"
    if c.get("count"):
        s += f" {cnt(c['count']) or '1枚'}"
    if c.get("negate"):
        s += " (でなければ)"
    return s


def act(a: D) -> str:
    bits = []
    if a.get("object"):
        bits.append(subj(a["object"]))
    if a.get("from_zones"):
        bits.append(f"{_zones(a['from_zones'])}から")
    if a.get("to_zone"):
        bits.append(f"{label(Zone(a['to_zone']))}へ")
    if a.get("count"):
        bits.append(cnt(a["count"]))
    for key, text in (("targets", "対象を取る"), ("optional", "任意")):
        if a.get(key):
            bits.append(text)
    for key in ("amount", "operation", "stat", "until", "at", "position", "to_controller"):
        if a.get(key) not in (None, False):
            bits.append(f"{key}={a[key]}")
    if a.get("per"):
        bits.append(f"×{a['per']['of']}")
    if a.get("condition"):
        bits.append(f"条件: {cond(a['condition'])}")
    if a.get("alternatives"):
        bits.append("または " + " / ".join(act(x) for x in a["alternatives"]))
    if a.get("token"):
        bits.append(f"トークン {json.dumps(a['token'], ensure_ascii=False)}")
    if a.get("sequence"):
        bits.insert(0, {"then": "その後", "also": "さらに"}[a["sequence"]])
    # Every other field (material_from, material_includes, equip_to, ...) as it is.
    bits += [_detail(k, v) for k, v in a.items() if k not in _ACT_SHOWN and v not in (None, [], {})]
    return f"{label(Verb(a['verb']))} 〈{'、'.join(b for b in bits if b)}〉"


_ACT_SHOWN = frozenset(
    {
        "verb", "object", "from_zones", "to_zone", "count", "targets", "optional", "amount",
        "operation", "stat", "until", "at", "position", "to_controller", "per", "condition",
        "alternatives", "token", "sequence", "span",
    }
)  # fmt: skip


def _event(ev: D) -> str:
    keys = ("from_zone", "to_zone", "cause", "as_material_for", "by")
    extra = "".join(f" {k}={ev[k]}" for k in keys if ev.get(k))
    if ev.get("direct_attack"):
        extra += " 直接攻撃"
    if ev.get("counterpart"):
        extra += f" 相手側: {subj(ev['counterpart'])}"
    subject = subj(ev.get("subject") or SELF)  # an omitted subject is the default: this card
    return f"{label(EventType(ev['event']))} 〈{subject}{extra}〉"


def _detail(key: str, value: Any) -> str:
    """Other fields of a modifier, with filters in words."""
    if isinstance(value, dict) and "op" in value:
        return f"{key}={flt(value)}"
    if isinstance(value, dict):
        inner = ", ".join(_detail(k, v) for k, v in value.items() if k != "span")
        return f"{key}=({inner})"
    if isinstance(value, list):
        items = [
            cond(v) if isinstance(v, dict) and "kind" in v else _detail("", v).lstrip("=")
            for v in value
        ]
        return f"{key}=[{', '.join(items)}]"
    return f"{key}={value}"


def effect_lines(e: D, indent: str = "") -> list[str]:
    head = f"{indent}- 効果{e['label']}: {KIND[e['kind']]}"
    if e.get("mandatory") is not None:
        head += " (強制)" if e["mandatory"] else " (任意)"
    return [head, *_body(e, indent)]


def _body(e: D, indent: str) -> list[str]:
    """The parts of an effect, or of one choice of it (choices hold the same parts)."""
    out: list[str] = []
    p = indent + "  - "
    if e.get("zones"):
        out.append(f"{p}有効なゾーン: {_zones(e['zones'])}")
    if e.get("frequencies"):
        out.append(f"{p}回数制限: {' + '.join(FREQ[f['scope']] for f in e['frequencies'])}")
    if e.get("frequency"):  # a choice's own limit
        out.append(f"{p}回数制限: {FREQ[e['frequency']['scope']]}")
    t = e.get("timing") or {}
    bits = []
    if t.get("turn"):
        bits.append(TURN[t["turn"]])
    if t.get("phases"):
        bits.append("・".join(t["phases"]))
    if t.get("opponent_turn_if") is not None:
        bits.append("相手ターンでも発動できる")
    if bits:
        out.append(f"{p}時点: {'、'.join(bits)}")
    out += [f"{p}きっかけ: {_event(ev)}" for ev in e.get("events", [])]
    out += [f"{p}条件: {cond(c)}" for c in e.get("conditions", [])]
    out += [f"{p}コスト: {act(a)}" for a in e.get("costs", [])]
    out += [f"{p}処理{i}: {act(a)}" for i, a in enumerate(e.get("actions", []), 1)]
    for i, ch in enumerate(e.get("choices", []), 1):
        out.append(
            f"{p}選択肢{i}" + (f" (条件: {cond(ch['condition'])})" if ch.get("condition") else "")
        )
        out += _body(ch, indent + "  ")
    for r in e.get("restrictions", []):
        bits = [CTRL.get(r["who"], "お互い"), str(r["kind"]), str(r["action"])]
        if r.get("subject"):
            bits.append(subj(r["subject"]))
        if r.get("filter"):
            bits.append(flt(r["filter"]))
        if r.get("from_zones"):
            bits.append(f"{_zones(r['from_zones'])}から")
        if r.get("material_for"):
            bits.append("素材: " + "・".join(r["material_for"]))
        if r.get("in_response_to"):
            bits.append(f"応答の禁止 ({subj(r['in_response_to'])})")
        bits.append(f"期間 {r['duration']}")
        out.append(f"{p}制約: {' / '.join(b for b in bits if b)}")
    for pr in e.get("protections", []):
        src = f", {flt(pr['source_filter'])}" if pr.get("source_filter") else ""
        conds = "; ".join(cond(c) for c in pr.get("conditions", []))
        when = f" 条件: {conds}" if conds else ""
        out.append(f"{p}耐性: {pr['against']} (by {pr.get('by', 'any')}{src}){when}")
    for m in e.get("modifiers", []):
        details = [_detail(k, v) for k, v in m.items() if k not in ("kind", "subject", "span")]
        extra = " ".join(d for d in details if d)
        subject = subj(m.get("subject") or SELF)
        out.append(f"{p}ルールの変更: {m['kind']} 〈{subject}〉 {extra}".rstrip())
    for rp in e.get("replacements", []):
        instead = f"{subj(rp.get('subject'))} が {rp.get('instead_of')} される代わりに"
        conds = "; ".join(cond(c) for c in rp.get("conditions", []))
        when = f" 条件: {conds}" if conds else ""
        what = act(rp["action"]) if rp.get("action") else ""
        out.append(f"{p}代わりの処理: {instead} {what}{when}")
    for lg in e.get("lingering", []):
        evs = ", ".join(label(EventType(ev["event"])) for ev in lg.get("events", []))
        acts = " / ".join(act(a) for a in lg.get("actions", []))
        out.append(f"{p}一定期間の効果 ({lg.get('duration')}): {evs} の度に → {acts}")
    for g in e.get("grants", []):
        out.append(f"{p}付与 (条件: {cond(g['condition']) if g.get('condition') else 'なし'}):")
        for ge in g.get("effects", []):
            out.extend(effect_lines(ge, indent + "    "))
    if e.get("annotations"):
        tags = ", ".join(a["pattern"] for a in e["annotations"])
        out.append(f"{p}タグ (細部は IR にない): {tags}")
    return out


def card_lines(index: IRIndex, cid: int, *, with_text: bool = False) -> list[str]:
    card = index.cards[cid]
    ir = index.irs[cid].model_dump(mode="json", exclude_defaults=True)
    stats = [
        f"{k} {v}"
        for k, v in (
            ("レベル", card.level),
            ("ランク", card.rank),
            ("リンク", card.link),
            ("攻撃力", card.atk),
            ("守備力", card.def_),
        )
        if v is not None
    ]
    kind = "・".join(sorted(card.monster_types)) if card.card_type == "monster" else card.card_type
    head = [card.attribute, card.race, kind, *stats]
    lines = [f"## {card.name}", " / ".join(h for h in head if h)]
    for al in ir.get("name_aliases", []):
        where = f" ({_zones(al['zones'])}で)" if al.get("zones") else ""
        lines.append(f"カード名を「{al['name']}」として扱う{where}")
    themes = [a["name"] for a in ir.get("archetypes", [])]
    if themes:
        lines.append(f"テーマ: {'、'.join(themes)}")
    summon = ir.get("summon", {})
    m = summon.get("materials")
    if m:
        slots = " ＋ ".join(
            f"{flt(s.get('filter')) or 'モンスター'} {cnt(s.get('count')) or '1体'}"
            for s in m.get("slots", [])
        )
        group = "; ".join(
            " ".join(
                str(x)
                for x in (g["kind"], g.get("property"), g.get("compare"), flt(g.get("filter")))
                if x
            )
            for g in m.get("group", [])
        )
        line = f"素材 ({m['method']}): {slots}"
        if group:
            line += f" [組の条件: {group}]"
        if m.get("min") or m.get("max"):
            line += f" [数: {m.get('min', '')}〜{m.get('max', '')}]"
        for src in m.get("extra_sources", []):
            line += f" [追加の取得元: {json.dumps(src, ensure_ascii=False)}]"
        lines.append(line)
    for pr in summon.get("alt_procedures", []):
        line = f"召喚の手順: {pr.get('method', 'special_summon')}"
        if pr.get("overlay_on"):
            line += f" 重ねる相手: {flt(pr['overlay_on'])}"
        conds = "; ".join(cond(c) for c in pr.get("conditions", []))
        if conds:
            line += f" 条件: {conds}"
        costs = " / ".join(act(a) for a in pr.get("costs", []))
        if costs:
            line += f" コスト: {costs}"
        if pr.get("from_zones"):
            line += f" {_zones(pr['from_zones'])}から"
        lines.append(line)
    if summon.get("normal_summonable") is False:
        lines.append("通常召喚できない")
    for ap in ir.get("activation_permits", []):
        lines.append(f"発動の許可: {ap['where']}")
    for e in ir.get("effects", []):
        lines.extend(effect_lines(e))
    for u in ir.get("unsupported", []):
        lines.append(f"- 未対応の記述 (IR にない): {u['note']}")
    if with_text:
        lines.append("カードテキスト:")
        lines.append(card.text)
        if card.pendulum_text:
            lines.append(f"[P] {card.pendulum_text}")
    return lines


def run_show(args: argparse.Namespace, repo: IRRepository) -> int:
    index = IRIndex.load(repo)
    by_name = {c.name: cid for cid, c in index.cards.items()}
    status = 0
    for name in args.card:
        cid = by_name.get(name)
        if cid is None:
            close = [n for n in by_name if name in n][:10]
            hint = f" (候補: {'、'.join(close)})" if close else ""
            print(f"エラー: 効果表現のあるカードが見つかりません: {name}{hint}", file=sys.stderr)
            status = 2
            continue
        if args.json:
            data = index.irs[cid].model_dump(mode="json", exclude_defaults=True)
            print(json.dumps({"name": name, "ir": data}, ensure_ascii=False, indent=2))
        else:
            print("\n".join(card_lines(index, cid, with_text=args.text)) + "\n")
    return status
