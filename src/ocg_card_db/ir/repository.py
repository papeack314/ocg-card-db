"""Persistence of Effect IR documents, their projections and run records."""

import json
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime
from importlib import resources
from typing import Any, Literal, Protocol

import psycopg
from psycopg.types.json import Jsonb

from ocg_card_db.ir.model import CardEffectIR, effect_events, iter_effects
from ocg_card_db.ir.vocab import EVENT_PARENTS, EventType, parent_pairs
from ocg_card_db.repository import RepositoryError

Status = Literal["extracted", "needs_review", "failed", "reviewed"]
CallOutcome = Literal[
    "success", "schema_error", "cid_mismatch", "rate_limited", "overloaded", "error"
]


@dataclass(frozen=True, slots=True)
class CardRecord:
    """A card row from the 001 tables, with what the IR pipeline needs."""

    cid: int
    name: str
    text: str
    pendulum_text: str | None
    content_hash: str
    card_type: Literal["monster", "spell", "trap"]
    monster_types: frozenset[str] = frozenset()
    attribute: str | None = None
    race: str | None = None
    level: int | None = None
    rank: int | None = None
    link: int | None = None
    atk: int | None = None
    def_: int | None = None
    spell_trap_type: str | None = None
    ruby: str | None = None
    """Reading of the name; archetypes also count by it (「予幻」 → 「テオリアライズ」)."""


@dataclass(frozen=True, slots=True)
class StoredIR:
    cid: int
    status: Status
    source_hash: str
    extractor_version: str
    ir: CardEffectIR | None
    review_reasons: tuple[str, ...] = ()
    error: str | None = None
    model: str | None = None


@dataclass(frozen=True, slots=True)
class CallRecord:
    run_id: str
    model: str
    cids: tuple[int, ...]
    outcome: CallOutcome
    duration_ms: int | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cache_read_tokens: int | None = None
    cost_usd_equiv: float | None = None
    error: str | None = None


@dataclass(frozen=True, slots=True)
class EvalRun:
    extractor_version: str
    model: str | None
    metrics: dict[str, Any]
    mismatches: list[dict[str, Any]]
    cases: list[dict[str, Any]] = field(default_factory=list)
    run_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class RunRound:
    """One round of a budgeted extraction run (spec FR-056)."""

    index: int
    processed: int
    extracted: int
    needs_review: int
    failed: int
    calls: int
    cost_usd_equiv: float
    total_cost_usd_equiv: float
    note: str = ""


class ReviewedOverwriteError(RepositoryError):
    """Raised when an extraction would overwrite a reviewed IR of unchanged text."""


class IRRepository(Protocol):
    def apply_schema(self) -> None: ...

    def load_cards(self, cids: Iterable[int] | None = None) -> list[CardRecord]: ...

    def stored(self, cids: Iterable[int] | None = None) -> dict[int, StoredIR]: ...

    def save_ir(
        self,
        ir: CardEffectIR,
        *,
        status: Status,
        extractor_version: str,
        model: str | None,
        review_reasons: Sequence[str] = (),
        allow_overwrite_reviewed: bool = False,
    ) -> None:
        """Store the document and rebuild its projections atomically.

        Refuses to replace a ``reviewed`` row whose ``source_hash`` matches the new one unless
        ``allow_overwrite_reviewed`` is set (review import does that).
        """
        ...

    def save_failure(
        self, cid: int, source_hash: str, *, extractor_version: str, model: str | None, error: str
    ) -> None: ...

    def add_call(self, record: CallRecord) -> None: ...

    def recent_calls(self, model: str, limit: int = 50) -> list[CallRecord]: ...

    def save_eval_run(self, run: EvalRun) -> None: ...

    def last_eval_run(self) -> EvalRun | None: ...

    def save_card_patterns(self, patterns: dict[int, dict[str, int]], catalog_version: int) -> None:
        """Replace the expression types recorded per card (FR-053)."""
        ...

    def cards_with_patterns(self, names: Iterable[str]) -> set[int]: ...

    def save_extraction_run(
        self,
        run_id: str,
        *,
        budget: float | None,
        rounds: Sequence[RunRound],
        stop_reason: str | None,
        finished: bool,
    ) -> None: ...


# ---------------------------------------------------------------- projections


@dataclass(frozen=True, slots=True)
class Projection:
    effects: list[tuple[Any, ...]]
    events: list[tuple[Any, ...]]
    actions: list[tuple[Any, ...]]
    restrictions: list[tuple[Any, ...]]
    materials: tuple[Any, ...] | None
    archetypes: list[tuple[Any, ...]]
    aliases: list[tuple[Any, ...]]


def _dump(model: Any) -> Any:
    return model.dump()


def project(ir: CardEffectIR) -> Projection:
    """Flatten a document into rows for the ir_* tables (pure function)."""
    effects, events, actions, restrictions = [], [], [], []
    for effect in iter_effects(ir.effects):
        span = effect.span
        effects.append(
            (
                ir.cid,
                effect.label,
                effect.kind,
                [str(z) for z in effect.zones],
                [f.scope for f in effect.frequencies],
                span.source if span else None,
                span.start if span else None,
                span.end if span else None,
            )
        )
        for seq, ev in enumerate(effect_events(effect)):
            events.append(
                (
                    ir.cid,
                    effect.label,
                    seq,
                    str(ev.event),
                    Jsonb(_dump(ev.subject)),
                    ev.from_zone,
                    ev.to_zone,
                    ev.cause,
                )
            )
        rows = [("cost", a) for a in effect.costs] + [("action", a) for a in effect.actions]
        rows += [("cost", a) for choice in effect.choices for a in choice.costs]
        rows += [("choice", a) for choice in effect.choices for a in choice.actions]
        rows += [(role, alt) for role, a in list(rows) for alt in a.alternatives]
        for seq, (role, action) in enumerate(rows):
            actions.append(
                (
                    ir.cid,
                    effect.label,
                    seq,
                    role,
                    str(action.verb),
                    [str(z) for z in action.from_zones],
                    action.to_zone,
                    action.controller,
                    Jsonb(_dump(action.object)),
                    action.targets,
                    action.optional,
                )
            )
        for rseq, r in enumerate(effect.restrictions):
            restrictions.append(
                (
                    ir.cid,
                    effect.label,
                    rseq,
                    r.who,
                    r.kind,
                    r.action,
                    Jsonb(r.filter.dump()) if r.filter else None,
                    [str(z) for z in r.from_zones],
                    r.duration,
                )
            )
    materials = None
    if ir.summon.materials:
        m = ir.summon.materials
        materials = (ir.cid, m.method, m.min, m.max, Jsonb(_dump(m)))
    archetypes = sorted({(ir.cid, a.name, a.relation) for a in ir.archetypes})
    aliases = sorted(
        {
            (ir.cid, a.name): (ir.cid, a.name, [str(z) for z in a.zones]) for a in ir.name_aliases
        }.values()
    )
    return Projection(effects, events, actions, restrictions, materials, archetypes, aliases)


# ---------------------------------------------------------------- PostgreSQL

_CARDS_SQL = """
SELECT c.cid, c.name, coalesce(c.text, ''), m.pendulum_text, c.content_hash, c.card_type_id,
       coalesce(array_agg(mt.name) FILTER (WHERE mt.name IS NOT NULL), '{}'),
       a.name, s.name, m.level, m.rank, m.link, m.atk, m.def, ste.name, c.ruby
FROM cards c
LEFT JOIN monsters m USING (cid)
LEFT JOIN attributes a ON a.id = m.attribute_id
LEFT JOIN species s ON s.id = m.species_id
LEFT JOIN card_monster_types cmt USING (cid)
LEFT JOIN monster_types mt ON mt.id = cmt.monster_type_id
LEFT JOIN spell_trap_effects ste ON ste.id = c.spell_trap_effect_id
{where}
GROUP BY c.cid, m.cid, a.name, s.name, ste.name
ORDER BY c.cid
"""

_CARD_TYPES: dict[int, Literal["monster", "spell", "trap"]] = {1: "monster", 2: "spell", 3: "trap"}


def load_ir_schema() -> bytes:
    return resources.files("ocg_card_db.ir").joinpath("schema.sql").read_bytes()


def _opt_int(value: object) -> int | None:
    return None if value is None else int(str(value))


class PostgresIRRepository:
    """IRRepository backed by a psycopg connection in autocommit mode."""

    def __init__(self, conn: psycopg.Connection[tuple[Any, ...]]) -> None:
        self._conn = conn

    def apply_schema(self) -> None:
        try:
            with self._conn.transaction():
                self._conn.execute(load_ir_schema())
                with self._conn.cursor() as cur:
                    roots: list[tuple[str, str | None]] = [
                        (str(e), None) for e in EventType if e not in EVENT_PARENTS
                    ]
                    pairs: list[tuple[str, str | None]] = [
                        (str(c), str(p)) for c, p in parent_pairs()
                    ]
                    cur.executemany(
                        "INSERT INTO ir_event_types (name, parent) VALUES (%s, %s)"
                        " ON CONFLICT DO NOTHING",
                        roots + pairs,
                    )
        except psycopg.Error as exc:
            raise RepositoryError(f"効果表現のスキーマの適用に失敗しました: {exc}") from exc

    def load_cards(self, cids: Iterable[int] | None = None) -> list[CardRecord]:
        where = ""
        params: tuple[Any, ...] = ()
        if cids is not None:
            where, params = "WHERE c.cid = ANY(%s)", (list(cids),)
        try:
            rows = self._conn.execute(_CARDS_SQL.replace("{where}", where), params).fetchall()
        except psycopg.Error as exc:
            raise RepositoryError(f"カードの読み込みに失敗しました: {exc}") from exc
        return [
            CardRecord(
                cid=int(r[0]),
                name=str(r[1]),
                text=str(r[2]),
                pendulum_text=str(r[3]) if r[3] else None,
                content_hash=str(r[4]),
                card_type=_CARD_TYPES[int(r[5])],
                monster_types=frozenset(str(t) for t in r[6]),
                attribute=r[7],
                race=r[8],
                level=_opt_int(r[9]),
                rank=_opt_int(r[10]),
                link=_opt_int(r[11]),
                atk=_opt_int(r[12]),
                def_=_opt_int(r[13]),
                spell_trap_type=r[14],
                ruby=r[15],
            )
            for r in rows
        ]

    def stored(self, cids: Iterable[int] | None = None) -> dict[int, StoredIR]:
        sql = (
            "SELECT cid, status, source_hash, extractor_version, ir, review_reasons, error, model"
            " FROM card_effect_irs"
        )
        params: tuple[Any, ...] = ()
        if cids is not None:
            sql += " WHERE cid = ANY(%s)"
            params = (list(cids),)
        try:
            rows = self._conn.execute(sql, params).fetchall()
        except psycopg.Error as exc:
            raise RepositoryError(f"効果表現の読み込みに失敗しました: {exc}") from exc
        result: dict[int, StoredIR] = {}
        for cid, status, source_hash, version, ir, reasons, error, model in rows:
            result[int(cid)] = StoredIR(
                cid=int(cid),
                status=status,
                source_hash=str(source_hash),
                extractor_version=str(version),
                ir=CardEffectIR.model_validate(ir) if ir is not None else None,
                review_reasons=tuple(reasons or ()),
                error=error,
                model=model,
            )
        return result

    def _guard_reviewed(self, cid: int, source_hash: str) -> None:
        row = self._conn.execute(
            "SELECT status, source_hash FROM card_effect_irs WHERE cid = %s FOR UPDATE", (cid,)
        ).fetchone()
        if row and row[0] == "reviewed" and str(row[1]) == source_hash:
            raise ReviewedOverwriteError(f"確認済みの効果表現は上書きできません (cid={cid})")

    def save_ir(
        self,
        ir: CardEffectIR,
        *,
        status: Status,
        extractor_version: str,
        model: str | None,
        review_reasons: Sequence[str] = (),
        allow_overwrite_reviewed: bool = False,
    ) -> None:
        proj = project(ir)
        try:
            with self._conn.transaction(), self._conn.cursor() as cur:
                if not allow_overwrite_reviewed:
                    self._guard_reviewed(ir.cid, ir.source_hash)
                cur.execute(
                    """
                    INSERT INTO card_effect_irs (cid, ir, ir_version, extractor_version,
                        source_hash, status, review_reasons, error, model, extracted_at,
                        reviewed_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, NULL, %s, now(),
                            CASE WHEN %s = 'reviewed' THEN now() END)
                    ON CONFLICT (cid) DO UPDATE SET
                        ir = EXCLUDED.ir, ir_version = EXCLUDED.ir_version,
                        extractor_version = EXCLUDED.extractor_version,
                        source_hash = EXCLUDED.source_hash, status = EXCLUDED.status,
                        review_reasons = EXCLUDED.review_reasons, error = NULL,
                        model = EXCLUDED.model, extracted_at = EXCLUDED.extracted_at,
                        reviewed_at = EXCLUDED.reviewed_at
                    """,
                    (
                        ir.cid,
                        Jsonb(ir.dump()),
                        ir.ir_version,
                        extractor_version,
                        ir.source_hash,
                        status,
                        Jsonb(list(review_reasons)),
                        model,
                        status,
                    ),
                )
                self._replace_projection(cur, ir.cid, proj)
        except ReviewedOverwriteError:
            raise
        except psycopg.Error as exc:
            raise RepositoryError(f"効果表現の保存に失敗しました (cid={ir.cid}): {exc}") from exc

    @staticmethod
    def _replace_projection(cur: psycopg.Cursor[tuple[Any, ...]], cid: int, p: Projection) -> None:
        for table in ("ir_effects", "ir_summon_materials", "ir_card_archetypes", "ir_name_aliases"):
            cur.execute(f"DELETE FROM {table} WHERE cid = %s", (cid,))  # children cascade
        cur.executemany(
            "INSERT INTO ir_effects (cid, label, kind, zones, frequency_scopes, span_source,"
            " span_start, span_end) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
            p.effects,
        )
        cur.executemany("INSERT INTO ir_effect_events VALUES (%s,%s,%s,%s,%s,%s,%s,%s)", p.events)
        cur.executemany(
            "INSERT INTO ir_actions VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)", p.actions
        )
        cur.executemany(
            "INSERT INTO ir_restrictions VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)", p.restrictions
        )
        if p.materials:
            cur.execute("INSERT INTO ir_summon_materials VALUES (%s,%s,%s,%s,%s)", p.materials)
        cur.executemany("INSERT INTO ir_card_archetypes VALUES (%s,%s,%s)", p.archetypes)
        cur.executemany("INSERT INTO ir_name_aliases VALUES (%s,%s,%s)", p.aliases)

    def save_failure(
        self, cid: int, source_hash: str, *, extractor_version: str, model: str | None, error: str
    ) -> None:
        try:
            with self._conn.transaction(), self._conn.cursor() as cur:
                self._guard_reviewed(cid, source_hash)
                cur.execute("DELETE FROM ir_effects WHERE cid = %s", (cid,))
                for table in ("ir_summon_materials", "ir_card_archetypes", "ir_name_aliases"):
                    cur.execute(f"DELETE FROM {table} WHERE cid = %s", (cid,))
                cur.execute(
                    """
                    INSERT INTO card_effect_irs (cid, ir, ir_version, extractor_version,
                        source_hash, status, error, model)
                    VALUES (%s, NULL, 0, %s, %s, 'failed', %s, %s)
                    ON CONFLICT (cid) DO UPDATE SET
                        ir = NULL, ir_version = 0, extractor_version = EXCLUDED.extractor_version,
                        source_hash = EXCLUDED.source_hash, status = 'failed',
                        review_reasons = '[]'::jsonb, error = EXCLUDED.error,
                        model = EXCLUDED.model, extracted_at = now(), reviewed_at = NULL
                    """,
                    (cid, extractor_version, source_hash, error, model),
                )
        except ReviewedOverwriteError:
            raise
        except psycopg.Error as exc:
            raise RepositoryError(f"失敗の記録に失敗しました (cid={cid}): {exc}") from exc

    def add_call(self, record: CallRecord) -> None:
        try:
            self._conn.execute(
                """
                INSERT INTO ir_extraction_calls (run_id, duration_ms, model, cids, outcome,
                    input_tokens, output_tokens, cache_read_tokens, cost_usd_equiv, error)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    record.run_id,
                    record.duration_ms,
                    record.model,
                    list(record.cids),
                    record.outcome,
                    record.input_tokens,
                    record.output_tokens,
                    record.cache_read_tokens,
                    record.cost_usd_equiv,
                    record.error,
                ),
            )
        except psycopg.Error as exc:
            raise RepositoryError(f"呼び出し記録の保存に失敗しました: {exc}") from exc

    def recent_calls(self, model: str, limit: int = 50) -> list[CallRecord]:
        rows = self._conn.execute(
            """
            SELECT run_id, model, cids, outcome, duration_ms, input_tokens, output_tokens,
                   cache_read_tokens, cost_usd_equiv, error
            FROM ir_extraction_calls WHERE model = %s ORDER BY started_at DESC LIMIT %s
            """,
            (model, limit),
        ).fetchall()
        return [
            CallRecord(
                run_id=r[0],
                model=r[1],
                cids=tuple(r[2]),
                outcome=r[3],
                duration_ms=r[4],
                input_tokens=r[5],
                output_tokens=r[6],
                cache_read_tokens=r[7],
                cost_usd_equiv=float(r[8]) if r[8] is not None else None,
                error=r[9],
            )
            for r in rows
        ]

    def save_eval_run(self, run: EvalRun) -> None:
        self._conn.execute(
            "INSERT INTO ir_eval_runs (extractor_version, model, metrics, mismatches, cases)"
            " VALUES (%s, %s, %s, %s, %s)",
            (
                run.extractor_version,
                run.model,
                Jsonb(run.metrics),
                Jsonb(run.mismatches),
                Jsonb(run.cases),
            ),
        )

    def save_card_patterns(self, patterns: dict[int, dict[str, int]], catalog_version: int) -> None:
        rows = [
            (cid, name, count, catalog_version)
            for cid, counts in patterns.items()
            for name, count in counts.items()
        ]
        try:
            with self._conn.transaction(), self._conn.cursor() as cur:
                cur.execute("DELETE FROM ir_card_patterns")
                cur.executemany("INSERT INTO ir_card_patterns VALUES (%s, %s, %s, %s)", rows)
        except psycopg.Error as exc:
            raise RepositoryError(f"カードごとの型の保存に失敗しました: {exc}") from exc

    def cards_with_patterns(self, names: Iterable[str]) -> set[int]:
        rows = self._conn.execute(
            "SELECT DISTINCT cid FROM ir_card_patterns WHERE pattern = ANY(%s)", (list(names),)
        ).fetchall()
        return {int(r[0]) for r in rows}

    def save_extraction_run(
        self,
        run_id: str,
        *,
        budget: float | None,
        rounds: Sequence[RunRound],
        stop_reason: str | None,
        finished: bool,
    ) -> None:
        self._conn.execute(
            """
            INSERT INTO ir_extraction_runs (run_id, budget, stop_reason, rounds, finished_at)
            VALUES (%s, %s, %s, %s, CASE WHEN %s THEN now() END)
            ON CONFLICT (run_id) DO UPDATE SET
                stop_reason = EXCLUDED.stop_reason, rounds = EXCLUDED.rounds,
                finished_at = EXCLUDED.finished_at
            """,
            (run_id, budget, stop_reason, Jsonb([asdict(r) for r in rounds]), finished),
        )

    def last_eval_run(self) -> EvalRun | None:
        row = self._conn.execute(
            "SELECT extractor_version, model, metrics, mismatches, cases, run_at"
            " FROM ir_eval_runs ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if row is None:
            return None
        return EvalRun(
            extractor_version=row[0],
            model=row[1],
            metrics=dict(row[2]),
            mismatches=list(row[3]),
            cases=list(row[4]),
            run_at=row[5],
        )


# ---------------------------------------------------------------- in memory


class InMemoryIRRepository:
    """IRRepository for unit tests."""

    def __init__(self, cards: Iterable[CardRecord] = ()) -> None:
        self.cards: dict[int, CardRecord] = {c.cid: c for c in cards}
        self.rows: dict[int, StoredIR] = {}
        self.projections: dict[int, Projection] = {}
        self.calls: list[CallRecord] = []
        self.eval_runs: list[EvalRun] = []
        self.card_patterns: dict[int, dict[str, int]] = {}
        self.extraction_runs: dict[str, dict[str, Any]] = {}
        self.schema_applied = False

    def apply_schema(self) -> None:
        self.schema_applied = True

    def load_cards(self, cids: Iterable[int] | None = None) -> list[CardRecord]:
        if cids is None:
            return sorted(self.cards.values(), key=lambda c: c.cid)
        wanted = set(cids)
        return [c for cid, c in sorted(self.cards.items()) if cid in wanted]

    def stored(self, cids: Iterable[int] | None = None) -> dict[int, StoredIR]:
        if cids is None:
            return dict(self.rows)
        wanted = set(cids)
        return {cid: row for cid, row in self.rows.items() if cid in wanted}

    def _guard(self, cid: int, source_hash: str) -> None:
        old = self.rows.get(cid)
        if old and old.status == "reviewed" and old.source_hash == source_hash:
            raise ReviewedOverwriteError(f"確認済みの効果表現は上書きできません (cid={cid})")

    def save_ir(
        self,
        ir: CardEffectIR,
        *,
        status: Status,
        extractor_version: str,
        model: str | None,
        review_reasons: Sequence[str] = (),
        allow_overwrite_reviewed: bool = False,
    ) -> None:
        if not allow_overwrite_reviewed:
            self._guard(ir.cid, ir.source_hash)
        # Round-trip through JSON like the database does.
        stored = CardEffectIR.model_validate(json.loads(json.dumps(ir.dump())))
        self.rows[ir.cid] = StoredIR(
            ir.cid,
            status,
            ir.source_hash,
            extractor_version,
            stored,
            tuple(review_reasons),
            None,
            model,
        )
        self.projections[ir.cid] = project(stored)

    def save_failure(
        self, cid: int, source_hash: str, *, extractor_version: str, model: str | None, error: str
    ) -> None:
        self._guard(cid, source_hash)
        self.rows[cid] = StoredIR(
            cid, "failed", source_hash, extractor_version, None, (), error, model
        )
        self.projections.pop(cid, None)

    def add_call(self, record: CallRecord) -> None:
        self.calls.append(record)

    def recent_calls(self, model: str, limit: int = 50) -> list[CallRecord]:
        return [c for c in reversed(self.calls) if c.model == model][:limit]

    def save_eval_run(self, run: EvalRun) -> None:
        self.eval_runs.append(run)

    def last_eval_run(self) -> EvalRun | None:
        return self.eval_runs[-1] if self.eval_runs else None

    def save_card_patterns(self, patterns: dict[int, dict[str, int]], catalog_version: int) -> None:
        self.card_patterns = {cid: dict(counts) for cid, counts in patterns.items()}

    def cards_with_patterns(self, names: Iterable[str]) -> set[int]:
        wanted = set(names)
        return {cid for cid, counts in self.card_patterns.items() if wanted & counts.keys()}

    def save_extraction_run(
        self,
        run_id: str,
        *,
        budget: float | None,
        rounds: Sequence[RunRound],
        stop_reason: str | None,
        finished: bool,
    ) -> None:
        self.extraction_runs[run_id] = {
            "budget": budget,
            "rounds": list(rounds),
            "stop_reason": stop_reason,
            "finished": finished,
        }
