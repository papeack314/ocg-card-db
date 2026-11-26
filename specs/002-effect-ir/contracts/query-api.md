# 検索・照合の契約 (Python API とクエリ形式)

後続機能 (計画器、AIエージェント) が CLI と同じ条件で使えるよう、検索・照合を Python の関数として公開する (FR-045)。
CLI の `ir search` / `ir match` は、この関数の薄い包みである。

## Python API (`ocg_card_db.ir.query`)

```python
class IRIndex:
    @classmethod
    def load(cls, repo: IRRepository, *, cids: Iterable[int] | None = None) -> "IRIndex": ...

    def search(self, query: RoleQuery, *, limit: int | None = None) -> list[SearchHit]: ...

    def consumers_of(self, ref: PartRef, *, limit: int | None = None) -> list[MatchHit]: ...
    def producers_for(self, ref: PartRef, *, limit: int | None = None) -> list[MatchHit]: ...
    def simultaneous_with(self, ref: PartRef, *, limit: int | None = None) -> list[MatchHit]: ...
```

- `IRIndex.load` は効果表現を読み込み、メモリ上の索引を作る (research R6)。状態が `failed` のカードは含めない。
- `PartRef`: `(cid, effect_label, part)`。`part` は `action:<n>`、`cost:<n>`、`event`、`condition`。
- **SearchHit**: `cid`, `card_name`, `effect_label` (カード単位の条件だけで一致した場合は null), `reasons: list[Reason]`, `spans: list[Span]`。
- **MatchHit**: `cid`, `card_name`, `effect_label`, `part`, `strength` (`always` 必ず満たす / `possible` 満たし得る / `unknown` 判定不能), `reasons: list[Reason]`。
- **Reason**: どの項目同士が一致したか (例: `{"left": "action:1.to_zone=gy", "right": "event.sent_to_gy(self)", "rule": "event_subsumption"}`)。
- 同じ入力に対して結果の順序は決定的である (一致の強さ、カード名の順)。
- 照合の結果は「つながり得るか」だけを判定するので、汎用の部分 (「墓地のモンスター」「装備カード」) は
  多くのカードとつながる。並べ替えは `ocg_card_db.ir.rank` で行う (research R16)。
- 照合は、移動するカードの側 (自分 / 相手) と、カードが置かれ得る場所 (EXデッキのモンスターは手札・デッキに
  ない) が合わない組を除く。

```python
class Ranker:
    def __init__(self, index: IRIndex): ...
    def rank_match(self, ref: PartRef, hits: Iterable[MatchHit], *,
                   context: Iterable[int] = ()) -> list[RankedHit]: ...
    def summonable(self, target: int, materials: Sequence[int]) -> bool | None: ...
```

- **RankedHit**: `hit`、`score`、`signals: [(signal, value, why)]`。信号は `link` (同じテーマ、名前・テーマの
  指定)、`context` (文脈のカードとの同じつながり)、`specific` (対象の狭さ)、`recovery` (資源として使う・誘発)、
  `strength`、`summonable` (文脈のカードだけで召喚できる)、`ease` (条件・コスト・制約の少なさ)。
- `context` はデッキやエンジンのカード (cid)。各カードを3枚まで使えるものとして召喚の可否を計算する。
  素材の組の制約 (「チューナーを含む」など) はまだ見ない。

## RoleQuery (クエリ形式)

YAML または JSON。すべての項目は任意で、指定した項目の and で絞り込む。`card` はカード単位の条件、
`effect` は「同じ1つの効果がすべて満たす」条件である。

```yaml
card:
  filter:                     # data-model 1.7 の Filter (カードの基本属性・テーマ所属)
    op: and
    args:
      - { op: monster_type, values: [synchro] }
      - { op: level, min: 5, max: 5 }
  summon:
    method: synchro
    generic_materials: true   # 素材の条件にテーマ名・カード名の指定がない
    group_contains: null      # 例: { op: monster_type, values: [tuner] }
effect:
  kind: [trigger]
  event:                      # 親子関係を考慮して照合する (FR-041)
    event: special_summoned
    subject: self
  action:                     # いずれかの処理 (コストを含めるかは role で指定)
    role: action              # action / cost / any
    verb: special_summon
    from_zones: [gy]
    to_zone: monster_zone
    object_filter: { op: monster_type, values: [tuner] }
  restriction:
    kind: only
    action: special_summon
    duration: this_turn
  frequency: while_face_up_once   # 回数制限のいずれかがこの種類 (IR v2)
  modifier:                   # ルールの変更 (data-model 1.14、IR v2)
    kind: damage_zero
    damage_to: opponent       # 省略可。both の変更にも一致する
```

付与された効果 (data-model 1.15、ラベル `"1.1"` など) も通常の効果と同じに検索・照合の対象になる。

照合の方向 `responders` (`ir match --direction responders`、評価ケースの `direction: responders`) は、
指定した効果に応答する効果を返す。「〜を含む効果が発動した時」「〜を含む効果の処理時」の条件
(`Subject.includes_any`) を、指定した効果の処理・コストと照合する (例: デッキから手札に加える効果 →《灰流うらら》)。

## 評価ケースの形式 (`evals/effect_ir/cases.yaml`)

```yaml
- id: ec2-roland-shiranui-search
  description: Lv5・汎用素材・特殊召喚時に誘発するSモンスター
  type: search
  query: { ... RoleQuery ... }
  expect_includes: ["焔聖騎士導－ローラン", "業神－不知火"]

- id: ec4-georgias-harun-loop
  description: ゲオルギアス③のコストから、ハールーン②を経て、ゲオルギアス②の条件に戻る
  type: match_chain
  steps:
    - { from: { card: "ドラグニティロード－ゲオルギアス", effect: "3", part: "cost:1" }, direction: consumers,
        expect_includes: [{ card: "ドラグニティナイト－ハールーン", effect: "2" }] }
    - { from: { card: "ドラグニティナイト－ハールーン", effect: "2", part: "action:1" }, direction: consumers,
        expect_includes: [{ card: "ドラグニティロード－ゲオルギアス", effect: "2" }] }
```

`type` は `search`、`match` (1段)、`match_chain` (複数段)、`simultaneous` の4種類。
`expect_includes` の全要素が結果に含まれれば合格とする。照合のケースは任意で `context` (文脈のカード名。
正解のカードは入れない) と `expect_within` (期待するカードがカード単位の順位でこの位以内) を持ち、
順位付けも確かめる。
