"""Gold data, component-wise comparison and evaluation runs (FR-030..FR-033, research R11)."""

import argparse
import json
import sys
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from ocg_card_db.ir.extractor import BatchItem, Extractor, describe
from ocg_card_db.ir.model import Action, CardEffectIR, Effect, Span, effect_events, iter_effects
from ocg_card_db.ir.pipeline import extractor_version, preprocess_card
from ocg_card_db.ir.repository import EvalRun, IRRepository
from ocg_card_db.ir.vocab import Verb, Zone

COMPONENTS = (
    "effects",
    "kind",
    "frequency",
    "events",
    "actions",
    "filters",
    "materials",
    "restrictions",
    "modifiers",
    "annotations",
    "archetypes",
)


class GoldError(Exception):
    """A gold file is invalid."""


@dataclass(frozen=True, slots=True)
class GoldEntry:
    path: Path
    ir: CardEffectIR


def _spans(node: Any) -> Iterable[Span]:
    if isinstance(node, Span):
        yield node
    elif isinstance(node, BaseModel):
        for name in type(node).model_fields:
            yield from _spans(getattr(node, name))
    elif isinstance(node, list):
        for item in node:
            yield from _spans(item)


def load_gold_file(path: Path) -> CardEffectIR:
    try:
        ir = CardEffectIR.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValidationError) as exc:
        raise GoldError(f"{path}: {exc}") from exc
    if any(span.quote is not None for span in _spans(ir)):
        raise GoldError(
            f"{path}: 正解データにカードテキストの文章 (span.quote) を含めないでください"
        )
    return ir


def load_gold(directory: Path) -> list[GoldEntry]:
    if not directory.exists():
        return []
    return [GoldEntry(p, load_gold_file(p)) for p in sorted(directory.glob("*.json"))]


def write_gold(ir: CardEffectIR, directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    clean = ir.model_copy(deep=True)
    for span in _spans(clean):
        span.quote = None
    path = directory / f"{ir.cid}.json"
    path.write_text(
        json.dumps(clean.dump(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return path


# ---------------------------------------------------------------- canonical forms


def _strip_spans(data: Any) -> Any:
    if isinstance(data, dict):
        return {k: _strip_spans(v) for k, v in data.items() if k != "span"}
    if isinstance(data, list):
        return [_strip_spans(v) for v in data]
    return data


_MONSTER_ONLY_OPS = {"attribute", "race", "level", "rank", "link", "atk", "def", "monster_type"}
_IS_MONSTER = {"op": "card_type", "values": ["monster"]}


def canonical(data: Any) -> Any:
    """Order-insensitive form that also merges equivalent wordings (research R11, 2026-11-25).

    and/or args and value lists are sorted; ``original: false`` is dropped; unknown filters compare
    equal whatever their note says; 「モンスター」 next to a condition only monsters have
    (attribute, race, level, ...) is dropped.
    """
    if isinstance(data, dict):
        out = {k: canonical(v) for k, v in data.items() if k != "span"}
        if out.get("original") is False:
            del out["original"]
        if out.get("op") == "unknown":
            return {"op": "unknown"}
        if out.get("op") == "and" and isinstance(out.get("args"), list):
            args = out["args"]
            if any(a.get("op") in _MONSTER_ONLY_OPS for a in args if isinstance(a, dict)):
                args = [a for a in args if a != _IS_MONSTER]
            if len(args) == 1:
                return args[0]
            out["args"] = args
        if out.get("op") in ("and", "or") and isinstance(out.get("args"), list):
            out["args"] = sorted(out["args"], key=lambda a: json.dumps(a, sort_keys=True))
        if isinstance(out.get("values"), list):
            out["values"] = sorted(out["values"])
        return out
    if isinstance(data, list):
        return [canonical(v) for v in data]
    return data


def canonical_materials(data: dict[str, Any] | None) -> Any:
    """Material specs that say the same thing compare equal.

    「モンスター」 as a slot filter says nothing (materials are monsters); a single plain slot
    「モンスター２体以上」 is the same as min 2 without slots; min/max are derived from the slots
    when they are not given.
    """
    if data is None:
        return None
    m = canonical(data)
    slots = []
    for slot in m.get("slots", []):
        slot = dict(slot)
        if slot.get("filter") in (None, _IS_MONSTER):
            slot.pop("filter", None)
        slots.append(slot)
    if len(slots) == 1 and "filter" not in slots[0]:
        count = slots[0].get("count", {"min": 1, "max": 1})
        if count.get("max") is None:
            if m.get("min") is None:
                m["min"] = count.get("min")
            slots = []
    if slots and m.get("min") is None:
        m["min"] = sum(s.get("count", {}).get("min", 1) for s in slots)
    if slots and m.get("max") is None:
        maxes = [s.get("count", {}).get("max", 1) for s in slots]
        m["max"] = None if any(x is None for x in maxes) else sum(maxes)
    m["slots"] = slots
    return m


def _key(data: Any) -> str:
    return json.dumps(canonical(data), sort_keys=True, ensure_ascii=False)


def _dump(model: BaseModel | None) -> Any:
    return None if model is None else model.dump()  # type: ignore[attr-defined]


def _all_actions(effect: Effect) -> list[tuple[str, Action]]:
    rows = [("cost", a) for a in effect.costs] + [("action", a) for a in effect.actions]
    rows += [("cost", a) for c in effect.choices for a in c.costs]
    rows += [("choice", a) for c in effect.choices for a in c.actions]
    return rows + [(role, alt) for role, a in list(rows) for alt in a.alternatives]


_SUMMON_FROM_EXTRA = {
    Verb.FUSION_SUMMON,
    Verb.SYNCHRO_SUMMON,
    Verb.XYZ_SUMMON,
    Verb.LINK_SUMMON,
}


def _action_key(role: str, a: Action) -> tuple[str, str, tuple[str, ...], str | None]:
    """Verb and movement, with implied parts filled in (research R11, 2026-11-25).

    Options are actions; the source falls back to the object's zones; zones on the field are
    「フィールド」; the destination falls back to the verb's default (捨てる → 墓地).
    """
    from ocg_card_db.ir.query import DEFAULT_TO_ZONE
    from ocg_card_db.ir.vocab import FIELD_ZONES

    zones = a.from_zones or a.object.zones
    if not zones and a.verb in _SUMMON_FROM_EXTRA:
        zones = [Zone.EXTRA_DECK]
    source = sorted({"field" if z in FIELD_ZONES else str(z) for z in zones})
    to_zone = a.to_zone or DEFAULT_TO_ZONE.get(a.verb)
    return ("action" if role == "choice" else role, str(a.verb), tuple(source), to_zone)


def _filters(effect: Effect) -> Counter[str]:
    found: Counter[str] = Counter()
    subjects = [a.object for _, a in _all_actions(effect)] + [
        e.subject for e in effect_events(effect)
    ]
    subjects += [c.subject for c in effect.conditions if c.subject]
    for subject in subjects:
        if subject.filter is not None:
            found[_key(_dump(subject.filter))] += 1
    for r in effect.restrictions:
        if r.filter is not None:
            found[_key(_dump(r.filter))] += 1
    return found


def effect_component(effect: Effect | None, component: str) -> Any:
    if effect is None:
        return None
    if component == "kind":
        return effect.kind
    if component == "frequency":
        return sorted((f.scope, f.count, tuple(sorted(f.shared_with))) for f in effect.frequencies)
    if component == "events":
        return sorted({(str(e.event), e.subject.ref) for e in effect_events(effect)})
    if component == "actions":
        return sorted(Counter(_action_key(role, a) for role, a in _all_actions(effect)).items())
    if component == "filters":
        return sorted(_filters(effect).items())
    if component == "restrictions":
        return sorted(
            Counter(
                _key(
                    {
                        "who": r.who,
                        "kind": r.kind,
                        "action": r.action,
                        "from": sorted(str(z) for z in r.from_zones),
                        "duration": r.duration,
                        "filter": _dump(r.filter),
                    }
                )
                for r in effect.restrictions
            ).items()
        )
    if component == "modifiers":
        return sorted(
            Counter(
                (m.kind, m.subject.ref, m.damage_to, m.damage_type, m.count)
                for m in effect.modifiers
            ).items(),
            key=repr,
        )
    if component == "annotations":
        return sorted(a.pattern for a in effect.annotations)
    raise ValueError(component)


# ---------------------------------------------------------------- comparison


@dataclass
class Comparison:
    hits: Counter[str] = field(default_factory=Counter)
    totals: Counter[str] = field(default_factory=Counter)
    mismatches: list[dict[str, Any]] = field(default_factory=list)

    def add(self, component: str, ok: bool, **detail: Any) -> None:
        self.totals[component] += 1
        if ok:
            self.hits[component] += 1
        else:
            self.mismatches.append({"component": component, **detail})

    def metrics(self) -> dict[str, float]:
        return {c: self.hits[c] / self.totals[c] for c in COMPONENTS if self.totals[c]}


def compare(gold: CardEffectIR, got: CardEffectIR | None, name: str, comp: Comparison) -> None:
    base = {"cid": gold.cid, "card": name}
    gold_effects = {e.label: e for e in iter_effects(gold.effects)}
    got_effects = {e.label: e for e in iter_effects(got.effects)} if got else {}
    comp.add(
        "effects",
        sorted(gold_effects) == sorted(got_effects),
        gold=sorted(gold_effects),
        got=sorted(got_effects) if got else None,
        **base,
    )
    for label, effect in gold_effects.items():
        other = got_effects.get(label)
        for component in (
            "kind",
            "frequency",
            "events",
            "actions",
            "filters",
            "restrictions",
            "modifiers",
            "annotations",
        ):
            g = effect_component(effect, component)
            o = effect_component(other, component)
            comp.add(component, g == o, effect=label, gold=g, got=o, **base)
    g_mat = _key(canonical_materials(_dump(gold.summon.materials)))
    o_mat = _key(canonical_materials(_dump(got.summon.materials))) if got else None
    comp.add("materials", g_mat == o_mat, gold=g_mat, got=o_mat, **base)
    # name_contains is derived from the card name at query time (CardFacts.in_archetype).
    g_arch = sorted((a.name, a.relation) for a in gold.archetypes if a.relation != "name_contains")
    o_arch = (
        sorted((a.name, a.relation) for a in got.archetypes if a.relation != "name_contains")
        if got
        else None
    )
    comp.add("archetypes", g_arch == o_arch, gold=g_arch, got=o_arch, **base)


def evaluate(gold: Sequence[GoldEntry], repo: IRRepository) -> tuple[Comparison, list[str]]:
    """Compare stored IRs with gold. Returns the comparison and warnings (stale gold)."""
    cids = [g.ir.cid for g in gold]
    cards = {c.cid: c for c in repo.load_cards(cids)}
    stored = repo.stored(cids)
    comp = Comparison()
    warnings: list[str] = []
    for entry in gold:
        card = cards.get(entry.ir.cid)
        if card is None:
            warnings.append(f"{entry.path.name}: ローカルDBにないカードです")
            continue
        if card.content_hash != entry.ir.source_hash:
            warnings.append(f"{entry.path.name}: カードテキストが変わった古い正解データです")
            continue
        row = stored.get(card.cid)
        got = row.ir if row and row.source_hash == card.content_hash else None
        compare(entry.ir, got, card.name, comp)
    return comp, warnings


# ---------------------------------------------------------------- few-shot examples


def _with_quotes(ir: CardEffectIR, text: str, ptext: str | None) -> dict[str, Any]:
    """Model-facing form of a gold IR: offsets become quotes, stored-only fields go away."""
    work = ir.model_copy(deep=True)
    for span in _spans(work):
        source = text if span.source == "text" else (ptext or "")
        if span.start is not None and span.end is not None:
            span.quote = source[span.start : span.end]
        span.start = span.end = None
    for effect in work.effects:
        effect.span = None
    data = work.dump()
    data.pop("source_hash", None)
    data.pop("ir_version", None)
    return data


def build_examples(
    repo: IRRepository, gold_dir: Path, *, limit: int = 3, exclude: Collection[int] = ()
) -> list[str]:
    """Render up to ``limit`` gold cards as input/output pairs, using texts from the local DB.

    ``exclude``: cards being evaluated must not be shown as examples.
    """
    if limit <= 0:
        return []
    try:
        gold = load_gold(gold_dir)
    except GoldError:
        return []
    cards = {c.cid: c for c in repo.load_cards([g.ir.cid for g in gold])}
    usable = [
        g
        for g in gold
        if g.ir.cid in cards
        and cards[g.ir.cid].content_hash == g.ir.source_hash
        and g.ir.cid not in exclude
    ]
    # Prefer cards with more effects: they show more of the vocabulary.
    usable.sort(key=lambda g: (-len(g.ir.effects), g.ir.cid))
    examples = []
    for entry in usable[:limit]:
        card = cards[entry.ir.cid]
        rendered = describe(BatchItem(card, preprocess_card(card)))
        output = json.dumps(
            _with_quotes(entry.ir, card.text, card.pendulum_text), ensure_ascii=False
        )
        examples.append(f"Input:\n{rendered}\n\nOutput card:\n{output}")
    return examples


# ---------------------------------------------------------------- fresh extraction (T072)


@dataclass
class FreshResult:
    comparison: Comparison
    calls: int = 0
    cost_usd_equiv: float = 0.0
    seconds: float = 0.0
    failed: list[str] = field(default_factory=list)
    extracted: dict[int, CardEffectIR] = field(default_factory=dict)


def fresh_evaluate(
    repo: IRRepository,
    gold: Sequence[GoldEntry],
    gold_dir: Path,
    make_extractor: Callable[[Sequence[str]], Extractor],
    *,
    examples: int = 3,
    folds: int = 2,
    batch_size: int = 5,
    concurrency: int = 2,
) -> FreshResult:
    """Extract the gold cards again and compare, without touching the stored IRs.

    The gold cards are split into ``folds``; each fold is extracted with few-shot examples taken
    from the other folds only, so no card is shown its own answer. Results live in memory;
    only the call records go to ``repo`` (they feed the per-model estimates).
    """
    from ocg_card_db.ir.pipeline import Pipeline, known_names, plan
    from ocg_card_db.ir.repository import InMemoryIRRepository

    cards = {c.cid: c for c in repo.load_cards([g.ir.cid for g in gold])}
    usable = sorted(
        (g for g in gold if g.ir.cid in cards and cards[g.ir.cid].content_hash == g.ir.source_hash),
        key=lambda g: g.ir.cid,
    )
    out = FreshResult(Comparison())
    all_cards = repo.load_cards()
    known = known_names(all_cards)
    for k in range(folds):
        fold = [g for i, g in enumerate(usable) if i % folds == k]
        if not fold:
            continue
        cids = {g.ir.cid for g in fold}
        extractor = make_extractor(build_examples(repo, gold_dir, limit=examples, exclude=cids))
        memory = InMemoryIRRepository([cards[c] for c in sorted(cids)])
        work = plan(memory.load_cards(), {}, version="fresh")
        Pipeline(memory, extractor, known, version="fresh").run(
            work, batch_size=batch_size, concurrency=concurrency
        )
        for call in memory.calls:
            repo.add_call(call)
            out.calls += 1
            out.cost_usd_equiv += call.cost_usd_equiv or 0.0
            out.seconds += (call.duration_ms or 0) / 1000
        stored = memory.stored()
        for entry in fold:
            row = stored.get(entry.ir.cid)
            if row is None or row.ir is None:
                out.failed.append(cards[entry.ir.cid].name)
            else:
                out.extracted[entry.ir.cid] = row.ir
            compare(entry.ir, row.ir if row else None, cards[entry.ir.cid].name, out.comparison)
    return out


# ---------------------------------------------------------------- command


def _run_fresh(args: argparse.Namespace, repo: IRRepository, gold: Sequence[GoldEntry]) -> int:
    """``ir eval --fresh``: extract the gold cards again with ``--model`` and compare (T072)."""
    from ocg_card_db.ir.commands import _confirm, _estimate_line, make_extractor

    print(
        f"正解データ {len(gold)} 枚を {args.model} で抽出し直して比べます"
        "(2組に分け、見本は他方の組から)。"
        f"見込み: {_estimate_line(len(gold), args, repo)}"
    )
    if not args.yes and not _confirm("続行しますか? [y/N] "):
        print("中止しました")
        return 0
    result = fresh_evaluate(
        repo,
        gold,
        args.gold,
        lambda examples: make_extractor(args.model, examples),
        examples=args.examples,
        batch_size=args.batch_size,
        concurrency=args.concurrency,
    )
    if args.save_dir is not None:
        for ir in result.extracted.values():
            write_gold(ir, args.save_dir)
        print(f"抽出し直した結果を保存しました: {args.save_dir} ({len(result.extracted)} 枚)")
    metrics = result.comparison.metrics()
    repo.save_eval_run(
        EvalRun(
            extractor_version=f"{extractor_version()}-fresh",
            model=args.model,
            metrics=metrics,
            mismatches=result.comparison.mismatches,
        )
    )
    if args.json:
        print(
            json.dumps(
                {
                    "model": args.model,
                    "metrics": metrics,
                    "cost_usd_equiv": result.cost_usd_equiv,
                    "calls": result.calls,
                    "mismatches": result.comparison.mismatches,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    comp = result.comparison
    print(
        f"モデル {args.model}: 呼び出し {result.calls} 回・換算 ${result.cost_usd_equiv:.2f}・"
        f"合計 {result.seconds / 60:.1f} 分"
    )
    for component in COMPONENTS:
        if component in metrics:
            print(
                f"  {component:<13} {metrics[component] * 100:5.1f}%"
                f"  ({comp.hits[component]}/{comp.totals[component]})"
            )
    if result.failed:
        print(f"  抽出できなかったカード: {', '.join(result.failed)}")
    return 0


def _print_metrics(comp: Comparison) -> None:
    metrics = comp.metrics()
    for component in COMPONENTS:
        if component in metrics:
            print(
                f"  {component:<13} {metrics[component] * 100:5.1f}%"
                f"  ({comp.hits[component]}/{comp.totals[component]})"
            )


def _run_compare_dir(
    args: argparse.Namespace, repo: IRRepository, gold: Sequence[GoldEntry]
) -> int:
    """``ir eval --compare-dir DIR``: compare saved extraction results again, without calls."""
    try:
        saved = {e.ir.cid: e.ir for e in load_gold(args.compare_dir)}
    except GoldError as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 2
    cards = {c.cid: c for c in repo.load_cards([g.ir.cid for g in gold])}
    comp = Comparison()
    for entry in gold:
        compare(entry.ir, saved.get(entry.ir.cid), cards[entry.ir.cid].name, comp)
    print(f"保存した結果 ({args.compare_dir}) を正解データ {len(gold)} 枚と比べます")
    _print_metrics(comp)
    if args.json:
        print(json.dumps(comp.mismatches, ensure_ascii=False, indent=2))
    return 0


def _format_delta(now: float, before: float | None) -> str:
    if before is None:
        return ""
    delta = now - before
    return f" ({'+' if delta >= 0 else ''}{delta * 100:.1f})"


def run_eval(args: argparse.Namespace, repo: IRRepository) -> int:
    try:
        gold = load_gold(args.gold)
    except GoldError as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 2
    if args.fresh:
        return _run_fresh(args, repo, gold)
    if args.compare_dir is not None:
        return _run_compare_dir(args, repo, gold)
    comp, warnings = evaluate(gold, repo)
    for warning in warnings:
        print(f"警告: {warning}", file=sys.stderr)

    from ocg_card_db.ir.cases import load_cases, run_cases

    case_results: list[dict[str, Any]] = []
    if args.cases.exists():
        case_results = run_cases(load_cases(args.cases), repo)

    previous = repo.last_eval_run()
    metrics = comp.metrics()
    run = EvalRun(
        extractor_version=extractor_version(),
        model=None,
        metrics=metrics,
        mismatches=comp.mismatches,
        cases=case_results,
    )
    repo.save_eval_run(run)

    failed_cases = [c for c in case_results if not c["passed"]]
    if args.json:
        print(
            json.dumps(
                {"metrics": metrics, "mismatches": comp.mismatches, "cases": case_results},
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(f"正解データ: {len(gold)} 枚 (比較 {comp.totals['effects']} 枚)")
        for component in COMPONENTS:
            if component in metrics:
                before = previous.metrics.get(component) if previous else None
                print(
                    f"  {component:<13} {metrics[component] * 100:5.1f}%"
                    f"  ({comp.hits[component]}/{comp.totals[component]})"
                    f"{_format_delta(metrics[component], before)}"
                )
        for m in comp.mismatches[:30]:
            print(f"  不一致 {m['card']} [{m.get('effect', '-')}] {m['component']}")
        if len(comp.mismatches) > 30:
            print(f"  … ほか {len(comp.mismatches) - 30} 件")
        if case_results:
            passed = len(case_results) - len(failed_cases)
            print(f"評価ケース: {passed}/{len(case_results)} 合格")
            for case in failed_cases:
                print(f"  不合格 {case['id']}: {case.get('detail', '')}")
    if args.strict and failed_cases:
        return 5
    return 0
