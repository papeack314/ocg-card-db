---

description: "Task list for 002 Effect IR"
---

# Tasks: カード効果の構造化表現 (Effect IR)

**Input**: Design documents from `specs/002-effect-ir/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/cli.md, contracts/query-api.md, quickstart.md

**Tests**: 憲章 原則I (NON-NEGOTIABLE) により、すべての実装タスクに pytest の単体テストを含める。単体テストは DB と `claude` コマンドに依存しない (research R13)。テストに使うカードテキストは、形式をまねた短い架空の文にする。

**Organization**: タスクはユーザーストーリーごとにまとめる。US1・US2 が P1、US3・US4 が P2、US5 が P3。

## Format: `[ID] [P?] [Story] Description`

- **[P]**: 並列に実行できる (別ファイルで、未完了のタスクに依存しない)
- **[Story]**: 対応するユーザーストーリー (US1〜US5)
- **(人)**: 運用者の作業を含むタスク。AI だけでは完了しない

## Path Conventions

単一パッケージ構成。ソースは `src/ocg_card_db/ir/`、テストは `tests/unit/ir/` と `tests/integration/ir/` (plan.md の Project Structure)。

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: 依存関係とディレクトリの準備

- [X] T001 `pyproject.toml` に `pydantic>=2` を実行時の依存として追加し、`pyyaml` を開発依存から実行時の依存へ移す (`types-pyyaml` は開発依存に残す)。`[tool.mypy]` に `plugins = ["pydantic.mypy"]` を加え、`uv sync` で `uv.lock` を更新する
- [X] T002 [P] パッケージとテストの骨格を作る: `src/ocg_card_db/ir/__init__.py`、`src/ocg_card_db/ir/prompts/`、`tests/unit/ir/__init__.py`、`tests/integration/ir/__init__.py`、`pilot/`、`evals/effect_ir/gold/` (空ディレクトリは `.gitkeep`)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: すべてのストーリーが使う語彙・型・前処理・格納

**⚠️ CRITICAL**: このフェーズが終わるまで、ユーザーストーリーの作業は始めない

- [X] T003 [P] 語彙を実装する: `Zone`、`Verb`、`EventType` を `StrEnum` で定義し、イベントの親子関係 (多重の親を許す) と `is_subevent(child, ancestor)` を提供する。値は `data-model.md` の Effect.zones、Action.verb、EventSpec.event (1.11 の木) に従う。日本語の表示名も持たせる。`src/ocg_card_db/ir/vocab.py`
- [X] T004 [P] T003 の単体テスト: FR-011 の包含関係 (S召喚⊂特殊召喚⊂召喚・特殊召喚、手札に戻る⊂ドロー以外で手札に加わる、素材として墓地へ⊂墓地へ送られる、破壊されて墓地へ⊂破壊・墓地へ) がすべて成り立ち、逆は成り立たないこと。`tests/unit/ir/test_vocab.py`
- [X] T005 効果表現の Pydantic モデルを実装する: CardEffectIR、Span、Effect、Frequency、Timing、EventSpec、Subject、Condition、Action、Count、Choice、Filter (判別共用体)、SummonSpec、MaterialSpec、MaterialSlot、GroupConstraint、MaterialSource、Procedure、Restriction、ArchetypeLink、NameAlias、Unsupported。フィールドと値の制約は `data-model.md` の各節 (Span.source/start/end、Effect.label/kind/zones、Frequency.scope/count/shared_with、Action.verb/from_zones/to_zone/controller/count/sequence、Filter.op、MaterialSpec.method/min/max/slots/group/extra_sources/treat_as_tuner、Restriction.who/kind/action/duration/condition、ArchetypeLink.relation、NameAlias.zones) に従う。追加の検証として Span.start < Span.end、Count.min ≤ Count.max を課す。`json_schema()` で `--json-schema` に渡せる JSON Schema (`$defs`/`$ref` を使う) を返す関数を用意する。`src/ocg_card_db/ir/model.py`
- [X] T006 T005 の単体テスト: 代表的な形 (素材条件を持つリンクモンスター、条件付き制約、●の選択肢、「その後」で続く処理、再帰した Filter) の往復 (dict → モデル → dict)、不正値 (未知の Verb、start ≥ end) の拒否、JSON Schema に `$defs` があり `additionalProperties: false` であること。`tests/unit/ir/test_model.py`
- [X] T007 [P] 規則に基づく前処理を実装する (research R3): ペンデュラム効果の分離、素材の行、召喚条件の文、回数制限の文とその対象ラベル、効果番号ごとの分割と「：」の位置、別名扱い (NameAlias.zones を含む)、テーマ扱い、「」内の参照の一覧を、`data-model.md` Span の文字位置付きで返す。テキストは NFC に正規化してから処理する。`src/ocg_card_db/ir/preprocess.py`
- [X] T008 [P] T007 の単体テスト: 架空の例文で、①②③の分割、「このカード名の①②の効果はそれぞれ１ターンに１度」「デュエル中に１度」「いずれか１つしか」「同一チェーン上では」の解釈 (data-model.md Frequency.scope/shared_with)、素材の行の切り出し、別名・テーマ扱い、ペンデュラムテキスト、効果のないテキスト。`tests/unit/ir/test_preprocess.py`
- [X] T009 前処理を DB の全カードに適用して例外が出ないこと、効果番号を持つカードで分割数が ① の出現と整合することを確かめる integration テストを書く (取りこぼしの多い書式があれば T007 を直す)。`tests/integration/ir/test_preprocess_all_cards.py`
- [X] T010 [P] DB の表を冪等な DDL で定義する: `card_effect_irs`、`ir_event_types`、`ir_effects`、`ir_effect_events`、`ir_actions`、`ir_restrictions`、`ir_summon_materials`、`ir_card_archetypes`、`ir_name_aliases`、`ir_eval_runs`、`ir_extraction_calls`。列と値の制約は `data-model.md` 3節 (card_effect_irs.status、ir_extraction_calls.outcome は CHECK 制約にする) に従う。`src/ocg_card_db/ir/schema.sql`
- [X] T011 `IRRepository` プロトコルと、インメモリ実装・PostgreSQL 実装を作る。操作: スキーマ適用 (T010 と `ir_event_types` の投入)、カードとテキストの取得、正本の保存と展開した表の作り直し (同じトランザクション)、状態の取得と更新、呼び出し記録の追加、評価結果の保存と直近の取得。`reviewed` の行は source_hash が一致する限り上書きを拒否する (data-model.md card_effect_irs.status、FR-024)。`src/ocg_card_db/ir/repository.py`
- [X] T012 T011 の単体テスト (インメモリ実装): 保存・読み込み、`reviewed` の上書き拒否、テキスト変更後の上書き許可。`tests/unit/ir/test_repository.py`
- [X] T013 T011 の integration テスト (PostgreSQL 実装): 正本の保存で展開した表が作り直されること、DDL を2回適用しても失敗しないこと。`tests/integration/ir/test_repository_pg.py`
- [X] T014 `ocg-card-db ir` サブコマンドの登録の骨格を作り、既存の CLI に組み込む (各サブコマンドは後続タスクで実装。終了コードの定義は `contracts/cli.md`)。`src/ocg_card_db/ir/cli.py`、`src/ocg_card_db/cli.py`

**Checkpoint**: 語彙・型・前処理・格納がそろい、各ストーリーに着手できる

---

## Phase 3: User Story 1 - パイロット集合の効果表現の作成と格納 (Priority: P1) 🎯 MVP

**Goal**: パイロット集合を指定して抽出を実行し、効果表現を格納する。変更のないカードは再抽出せず、中断から再開できる。

**Independent Test**: quickstart の手順2〜5。3枚の抽出、再実行で呼び出し0回、全件抽出と件数の報告。

### Tests for User Story 1

- [X] T015 [P] [US1] パイロット集合の解決のテスト: テーマ名 (カード名に含む/「」内で参照)、カード名の完全一致、解決できない名前の報告。`tests/unit/ir/test_pilot.py`
- [X] T016 [P] [US1] 抽出器のテスト: 偽のコマンド実行関数で `claude -p` の引数 (`--output-format json`、`--json-schema`、`--tools ""`、`--safe-mode`、`--system-prompt`、`--no-session-persistence`、`--model`、一時ディレクトリ) を検証し、結果の解釈 (`structured_output`、`is_error`、`subtype`、`api_error_status`、`usage`、`total_cost_usd`) と分類 (data-model.md ir_extraction_calls.outcome) を検証する。`tests/unit/ir/test_extractor.py`
- [X] T017 [P] [US1] 自動検証のテスト: research R9 の5条件それぞれで要レビュー/失敗になること、問題がなければ `extracted` になること。`tests/unit/ir/test_validate.py`
- [X] T018 [P] [US1] 抽出の流れのテスト (偽の抽出器とインメモリのリポジトリ): 対象の決定 (未抽出・テキスト変更・失敗のみ、`--reextract all-unreviewed`)、効果のないカードは抽出器を呼ばないこと、5枚ずつのまとめ、利用枠の上限で停止して終了コード4、再実行で未完了から再開、件数の集計。`tests/unit/ir/test_pipeline.py`

### Implementation for User Story 1

- [X] T019 [US1] パイロット集合の定義の読み込みと解決を実装する (research R12)。`src/ocg_card_db/ir/pilot.py`
- [X] T020 [US1] パイロット集合の定義を作る: テーマ (エルフェンノーツ、メディウス、獄神、アルス＝マグナ、アルトメギア、ドゥームズ、ハーピィ、アマゾネス、レイズ・ムーン) と評価ケースのカード (spec の Input の一覧に、神幻学都アルス＝マグナ、燿ける聖詩の獄神精、ハーピィ・レディ－華麗なる分身－ を加える)。汎用カードの欄は空にしておく。`pilot/pilot_set.yaml`
- [X] T021 [US1] (人) 汎用カード約200枚の候補を AI が作成し、運用者が確認・修正して `pilot/pilot_set.yaml` の汎用カードの欄に確定する (FR-009)。候補は手札誘発、汎用の魔法・罠、汎用の EX モンスター (リンク・ランク4/5・シンクロ・融合) を中心にし、DB に存在する名前であることを `ir extract --dry-run` で確かめる
- [X] T022 [US1] 抽出の指示のテンプレートを書く: 役割 (カードテキストを効果表現に変換する)、語彙の説明 (英語の指示に日本語の用例を併記、`data-model.md` 1.3〜1.12)、前処理の結果の使い方、未対応の記述の扱い、`cid` を必ず返すこと。見本 (few-shot) の差し込み位置を設ける (中身は実行時に正解データとローカルDBのテキストから作る)。`src/ocg_card_db/ir/prompts/extract.md`
- [X] T023 [US1] `Extractor` プロトコルと `ClaudeCliExtractor` を実装する (research R2): 指示と見本の組み立て、出力スキーマ `{"cards": [CardEffectIR...]}` の生成、子プロセスの実行 (タイムアウト付き)、結果の解釈と分類、呼び出し記録の作成。`src/ocg_card_db/ir/extractor.py`
- [X] T024 [US1] 自動検証を実装する (research R9): 前処理との整合 (効果数、回数制限の対象、素材の行の有無)、未対応の記述、参照の解決 (ローカルDBのカード名とテーマ)、文字範囲の被覆率90%。理由を `card_effect_irs.review_reasons` 用に返す (data-model.md card_effect_irs.status)。`src/ocg_card_db/ir/validate.py`
- [X] T025 [US1] 抽出の流れを実装する: 対象の決定、規則だけで済むカード (効果なし) の処理、まとめと並列実行、カードごとの即時格納、利用枠・過負荷での停止、件数の集計 (FR-003〜FR-008)。`src/ocg_card_db/ir/pipeline.py`
- [X] T026 [US1] `ir extract` と `ir status` を実装する: 進捗バー、実行前の確認と `--dry-run`、見込みの計算 (`ir_extraction_calls` の実績平均、実績がなければ既定値と明示)、終了コード (`contracts/cli.md`)。`src/ocg_card_db/ir/cli.py`
- [X] T027 [US1] CLI の単体テスト: 引数の解釈、`--dry-run` で抽出器を呼ばないこと、確認で No を選ぶと何もしないこと、終了コード。`tests/unit/ir/test_cli_extract.py`
- [X] T028 [US1] (人) quickstart 手順3・4 を実行する: 3枚 (死者蘇生、ドラグニティロード－ゲオルギアス、業神－不知火) を実際の `claude -p` で抽出し、ゲオルギアスの効果表現が US1 シナリオ5 を満たすこと、再実行で呼び出しが0回であることを確認する。1回あたりの実測 (所要時間・トークン・換算額) を記録し、見込みを更新する
- [X] T029 [US1] (人) パイロット集合の全件を抽出し (quickstart 手順5)、要レビューの理由の内訳を確認して、T022 の指示と T007 の前処理を改善する。改善後に `--reextract all-unreviewed` で再抽出する
- [X] T029a [US1] (人) IR v2 (回数制限のリスト、付与する効果、ルールの変更、数) で全件を `--reextract all-unreviewed` で再抽出し、`unsupported` の残りを確認する。汎用カードの記述は「表現できない」のまま残さない (research.md の運用者の指摘)
  - **2026-11-25 打ち切り**: 全件抽出を2回行ったが、語彙の不足を後追いで見つけて抽出し直す進め方は収束しなかった (research R15)。残りの作業は Phase 9 に置き換える

**Checkpoint**: パイロット集合の効果表現が格納され、状態と件数を確認できる (SC-001, SC-002, SC-004, SC-007, SC-008)

---

## Phase 4: User Story 2 - 正解データに対する精度の評価 (Priority: P1)

**Goal**: 正解データと抽出結果を構成要素ごとに比較し、一致率と不一致の一覧、前回との差分を出す。

**Independent Test**: 正解データの一部を書き換えて評価し、書き換えた箇所が不一致として報告されること (テストでは架空の正解データを使う)。

### Tests for User Story 2

- [X] T030 [P] [US2] 一致判定のテスト: research R11 の判定規則 (効果の分割、回数制限、イベントの集合、処理の多重集合、正規化後のフィルター、素材条件、制約、テーマ所属) ごとに、一致・不一致の例。`tests/unit/ir/test_evaluate.py`
- [X] T031 [P] [US2] 正解データの読み込みのテスト: カードテキストの文章を含むファイル (Span 以外に元テキストの文字列を持つもの) を拒否すること、source_hash が現在のテキストと違うものを「古い正解」として報告すること。`tests/unit/ir/test_gold.py`

### Implementation for User Story 2

- [X] T032 [US2] 正解データの読み込みと検証を実装する (data-model.md 4節、FR-030)。`src/ocg_card_db/ir/evaluate.py`
- [X] T033 [US2] 構成要素ごとの比較、一致率、不一致の一覧、評価結果の保存 (`ir_eval_runs`) と前回との差分を実装する (FR-031, FR-033)。`src/ocg_card_db/ir/evaluate.py`
- [X] T034 [US2] `ir eval` を実装する (評価ケースの実行は Phase 8 で追加する。`--json` 出力を含む)。`src/ocg_card_db/ir/cli.py`
- [X] T035 [US2] 抽出器の見本 (few-shot) を正解データから組み立てる処理を実装する: 正解データの Span とローカルDBのカードテキストから例文を作り、指示に差し込む (data-model.md 4節)。`src/ocg_card_db/ir/extractor.py`
- [X] T036 [US2] T035 の単体テスト: 見本の文章がローカルDBのテキストから組み立てられ、リポジトリのファイルには文章が含まれないこと。`tests/unit/ir/test_extractor_fewshot.py`

**Checkpoint**: 正解データがあれば、構成要素ごとの精度を測り、改善の前後を比べられる

---

## Phase 5: User Story 3 - 役割によるカード検索 (Priority: P2)

**Goal**: 基本属性と効果表現の項目を組み合わせ、イベントの親子関係を考慮してカードを検索する。

**Independent Test**: US3 の Acceptance Scenarios 1〜5 を、架空のカードの効果表現 (テスト用) と、パイロット集合 (integration) の両方で確かめる。

### Tests for User Story 3

- [X] T037 [P] [US3] 述語木のテスト: 正規化、包含 (`A ⊆ B`)、交差の可能性、判定不能 (Filter.op = unknown) の扱い (research R8、data-model.md 1.7 Filter)。例: 「墓地の『レイズ・ムーン』モンスター」⊆「墓地のモンスター」、「Sモンスター」と「融合・S・Xモンスター」は交差する、「光属性」と「闇属性」は交差しない。`tests/unit/ir/test_filters.py`
- [X] T038 [P] [US3] 検索のテスト: 架空のカードで、親のイベントによる検索が子のイベントの効果に一致すること、`card` と `effect` の条件の組み合わせ、結果の順序が決定的であること、根拠 (Reason) が付くこと。`tests/unit/ir/test_query_search.py`

### Implementation for User Story 3

- [X] T039 [US3] 述語木の正規化・包含・交差を実装する。`src/ocg_card_db/ir/filters.py`
- [X] T040 [US3] `RoleQuery` のモデル (`contracts/query-api.md`) と、`IRIndex.load` (メモリ上の索引) と `IRIndex.search` を実装する (FR-040, FR-041, FR-044, FR-045)。`src/ocg_card_db/ir/query.py`
- [X] T041 [US3] `ir search` を実装する (YAML/JSON のクエリ、結果に元テキストを表示、`--json`)。`src/ocg_card_db/ir/cli.py`
- [X] T042 [US3] パイロット集合で US3 の Acceptance Scenarios 1〜5 を確かめる integration テストを書く (抽出済みの DB が前提。未抽出なら skip)。`tests/integration/ir/test_search_scenarios.py`

**Checkpoint**: 役割の条件でカードを引ける

---

## Phase 6: User Story 4 - 効果が生む資源と使う資源の照合 (Priority: P2)

**Goal**: ある処理・効果を起点に、資源を使う効果・資源を生む効果・同時に誘発し得る効果を、一致の強さと根拠つきで照合する。

**Independent Test**: US4 の Acceptance Scenarios 1〜4 を、架空のカード (単体) とパイロット集合 (integration) で確かめる。

### Tests for User Story 4

- [X] T043 [P] [US4] 照合のテスト: 処理の移動先とイベントの照合 (「墓地へ送る」→「墓地へ送られた場合」)、処理の移動先と他の効果の処理の移動元・コスト・条件の照合 (「墓地へ送る」→「墓地から特殊召喚」)、装備と「装備している限り」の条件の照合、同じ出来事で誘発する効果の照合、強さ (`always`/`possible`/`unknown`) の判定 (`contracts/query-api.md` MatchHit.strength)。`tests/unit/ir/test_query_match.py`

### Implementation for User Story 4

- [X] T044 [US4] `IRIndex.consumers_of`、`producers_for`、`simultaneous_with` と `MatchHit`・`Reason` を実装する (FR-042〜FR-045)。`src/ocg_card_db/ir/query.py`
- [X] T045 [US4] `ir match` を実装する (`--direction`、`--part`、`--json`)。`src/ocg_card_db/ir/cli.py`
- [X] T046 [US4] パイロット集合で US4 の Acceptance Scenarios 1〜4 を確かめる integration テストを書く。`tests/integration/ir/test_match_scenarios.py`

**Checkpoint**: 「カードを使った後」を照合できる

---

## Phase 7: User Story 5 - 確信度の低い抽出結果の人手レビュー (Priority: P3)

**Goal**: 要レビューのカードを書き出して修正・承認し、確認済みの効果表現を再抽出から守る。正解データの作成にも同じ手順を使う。

**Independent Test**: 1枚を修正して承認し、再抽出しても保持されること。テキストが変わると再びレビュー対象になること。

### Tests for User Story 5

- [X] T047 [P] [US5] レビューのテスト: 書き出したファイルにカードテキストの文章が含まれないこと、読み込みでの検証、source_hash の不一致の拒否、`reviewed` への更新、`--as-gold` での正解データの書き出し、確認済みが再抽出で上書きされないこと (data-model.md card_effect_irs.status、2節の状態遷移)。`tests/unit/ir/test_review.py`

### Implementation for User Story 5

- [X] T048 [US5] レビューの書き出し・読み込みを実装する (research R10)。`src/ocg_card_db/ir/review.py`
- [X] T049 [US5] `ir review export` と `ir review import [--as-gold]` を実装する (書き出し時に元テキストと理由を画面に表示)。`src/ocg_card_db/ir/cli.py`
- [ ] T050 [US5] (人) 正解データ約200枚を作成する (2026-11-25: まず T070 の見本30枚を作り、見本で抽出方法を固めてから広げる): 評価ケースのカードとテーマの主要カードを優先し、抽出結果を下書きにして修正し、`ir review import --as-gold` で `evals/effect_ir/gold/` に書き出す

**Checkpoint**: 要レビューのカードを解消でき、正解データがそろう

---

## Phase 8: Polish & Cross-Cutting Concerns

**Purpose**: 評価ケースによる受け入れ確認と仕上げ

- [X] T051 評価ケースのファイルを書く: SC-005 の6項目と、US3・US4 の Acceptance Scenarios を `contracts/query-api.md` の形式で記述する。`evals/effect_ir/cases.yaml`
- [X] T052 評価ケースの実行 (`search`、`match`、`match_chain`、`simultaneous`) を `ir eval` に組み込み、`--strict` で不合格があれば終了コード5を返す (FR-032)。`src/ocg_card_db/ir/evaluate.py`
- [X] T053 T052 の単体テスト (架空のカードと架空のケース)。`tests/unit/ir/test_eval_cases.py`
- [ ] T054 (人) `ir eval --strict` を実行し、SC-003 の一致率と SC-005 の全ケース合格を確認する。届かない構成要素は、指示・前処理・語彙を改善して再抽出・再評価する
- [X] T055 [P] 検索・照合の性能を確かめる integration テスト: パイロット集合で `IRIndex.load` と代表的な検索・照合が5秒以内に終わること (SC-006)。`tests/integration/ir/test_performance.py`
- [X] T056 [P] README に `ocg-card-db ir` の使い方 (前提: Claude Code にログイン済み、パイロット集合、抽出、レビュー、評価、検索・照合) を追記する。`README.md`
- [ ] T057 quickstart.md の手順1〜8 を通しで実行して確認する。`specs/002-effect-ir/quickstart.md`
- [X] T058 品質ゲートを実行する: `uv run ruff format`、`uv run ruff check`、`uv run mypy`、`uv run pytest` (憲章 II)

---

## Phase 9: 全カードに実行できるプロセス (方針の転換 2026-11-25)

**Purpose**: 全カード (14,408枚) に実行できる抽出のプロセスを組み立て、パイロット集合で検証する (spec FR-050〜FR-057、SC-009〜SC-013、research R15、plan「方針の転換」)

**Independent Test**: 全カードの棚卸しがモデルを呼ばずに終わり、型ごとの出現枚数と当たらない文が出る。語彙の型を1つ変えると、その型を含むカードだけが再抽出の対象になる。上限額を指定した抽出が、中断からの再開を含めて確認なしに進み、回ごとの実績が報告される

### Tests for Phase 9

- [X] T060 [P] 棚卸しのテスト (架空の短い文): 効果の区切りから文への分割、目録の型の付与 (1つの文に複数の型)、どの型にも当たらない文の頻度順の集計、出力ファイルにカードテキストの文章を含めないこと。`tests/unit/ir/test_inventory.py`
- [X] T061 [P] 影響範囲の再抽出のテスト (偽の抽出器とインメモリのリポジトリ): `--reextract patterns --pattern X` の対象が型 X を含むカードだけであること、確認済みのカードは対象にしないこと (SC-012)。`tests/unit/ir/test_pipeline.py`
- [X] T062 [P] 上限額での実行のテスト: 上限額に達する前に止まること、利用枠の上限で止まった後に待って再開すること、回ごとの実績と累計の集計、全カードの見込みの計算。`tests/unit/ir/test_pipeline.py`、`tests/unit/ir/test_cli_extract.py`
- [X] T063 [P] 受け皿のテスト: `annotations` だけのカードが要レビューにならないこと、網羅率に数えること、検索・照合で判定不能として扱うこと。`tests/unit/ir/test_validate.py`、`tests/unit/ir/test_query_search.py`

### Implementation for Phase 9

- [X] T064 目録の初版を作る: これまでの未対応の記述と処理のメモ書き (約220件) と、語彙の各項目から、表現の型 (名前、正規表現、対応する効果表現の要素) を起こす。カードテキストの文章は含めない。`src/ocg_card_db/ir/catalog.yaml`
- [X] T065 棚卸しを実装し、`ir inventory` (型ごとの出現枚数、どの型にも当たらない文の頻度順の一覧。一覧はリポジトリの外に書き出す) を加える (FR-050)。`src/ocg_card_db/ir/inventory.py`、`src/ocg_card_db/ir/cli.py`
- [X] T066 (人) 全カードの棚卸しを実行し、当たらない文を頻度順に見て目録を補う。当たらない文が5%以下になるまで繰り返す (SC-013。モデルは呼ばない)
  - 2026-11-25: AI が5回の棚卸しで目録の初版を補い、当たらない文は 48.0% → 3.6% (全カード)、0.6% (パイロット集合) になった (research R15「棚卸しの結果」)。運用者の確認待ち
- [X] T067 (人) 語彙を固定する: 型ごとに「項目で持つ」か「タグで持つ」かを決める (FR-051、FR-052a。基準は plan「語彙の固定の基準」、候補は research R15「受け皿の形と線引き」)。これまでに追加した項目も見直し、使われないものは受け皿に移して指示とスキーマを短くする。IR の版を上げ、data-model.md と指示を更新する。`src/ocg_card_db/ir/model.py`、`src/ocg_card_db/ir/prompts/extract.md`
- [X] T068 受け皿 `Effect.annotations` を実装する: 効果ごとの型付きのタグ (目録の型の名前と元テキストの範囲)。目録にない型は未対応の記述にする。検証では要レビューの理由にせず、網羅率に数える。検索・照合では判定不能な部分のある効果として示す (FR-052)。`src/ocg_card_db/ir/model.py`、`validate.py`、`query.py`
- [X] T069 カードごとの型を `ir_card_patterns` に記録し、`ir extract --reextract patterns --pattern ...` を加える (FR-053)。`src/ocg_card_db/ir/schema.sql`、`repository.py`、`pipeline.py`、`cli.py`
- [X] T070 `ir extract --budget <換算額>` を加える: 上限の範囲で分割して実行し、利用枠の上限では待って自動で再開する。回ごとの処理枚数・成功・要レビュー・失敗・換算額と累計を表示し、記録する。`--dry-run` で全カードの見込みも示す (FR-055〜FR-057)。`src/ocg_card_db/ir/pipeline.py`、`cli.py`、`repository.py`
- [X] T071 (人) 正解データの見本を作る: 型の偏りを考えて汎用カード中心に30枚程度を選び、抽出結果を下書きに修正して `ir review import --as-gold` で保存する (FR-054)
- [X] T072 (人) 見本で抽出方法を比べる: 指示の版、モデル (例: 既定のモデルと、より安いモデル) ごとの一致率と換算額を記録する (SC-011)
- [X] T073 (人) パイロット集合を上限額を指定して抽出し、完了の条件 (SC-005、SC-009〜SC-013) を確認する。満たさない構成要素は、語彙ではなく指示か見本を直す (語彙を変える場合は T069 の影響範囲の再抽出を使う)
- [X] T074 (人) 全カードの見込み (FR-057) を添えて、全カードの抽出を運用者に諮る
  - 2026-11-26 運用者の決定: モデルは haiku (見本の精度で十分と判断)。全件ではなく、スターターデッキ2017の《ビットロン》以降に登録されたカード (cid 13029 以上、6,030枚) を新しい順に抽出する (10期以降は汎用カード以外もテーマとして使われているものが多いため)
- [X] T086 `ir extract --since-card ビットロン --model haiku --budget` で、《ビットロン》以降のカードを新しい順に抽出する
  - 2026-11-27 完了: 60回・換算 $16.75、待ちなし。抽出済み 4,258枚、要レビュー 1,750枚 (29%、未対応の記述 1,511枚)。評価ケースは11/12 (順位の基準1件が 3位→5位)。評価ケースの実行が約32分 (パイロットでは3秒) で、照合の高速化が要る
- [X] T087 (人) IR なしの比較: 同じ問いをカードテキストの全文検索だけで解かせる (research R16)
- [X] T088 照合の高速化: 動詞・イベント・ゾーンごとの索引か、照合の辺の事前計算で、1回の照合を数秒にする
- [ ] T089 未対応の記述を種類ごとに集計し、多いものを語彙・タグに加えて、その型を含むカードだけを再抽出する
  - 2026-11-27: 1,756件を内容で分類した (vocabulary.md 6節)。既存のタグで表せる種類を指示に明記し、該当する348枚を haiku で再抽出した (換算 $1.35): 要レビュー 348 → 180枚、未対応の記述 446 → 205件。範囲全体の要レビューは 1,750 → 1,582枚 (29% → 26%)。見本での haiku の一致率は変わらない (処理 91.0%)。項目・タグに加える案 (6.2、6.3) は運用者の承認待ち
  - 2026-11-27〜28: 6.2・6.3 を全て承認され実装した (目録の版 7)。追加した型を含む 1,136枚を haiku で再抽出した (換算 $3.07。途中、patterns モードが回ごとに同じカードを選び直す不具合で最初の100枚を35回抽出し、換算 約 $11.5 を無駄にした。修正済み)。範囲全体で要レビュー 1,582 → 1,424枚 (24%)、未対応の記述 1,514 → 1,291件。新しい項目の使用: on_leave 187枚、counterpart 104枚、level_sum 74枚、summon_negated 68枚、targeted 41枚、any_of 39枚 (型が当たったのは177枚で、haiku は「または」を使い切れていない)。評価ケースの順位の基準を1件 (死者蘇生 98→104位) 置き直した
- [X] T090 評価ケースの順位の基準を、抽出済みの規模 (約6,000枚) で測り直す
- [X] T076 照合の余計な組を除く: 移動するカードの側 (自分 / 相手) とカードが置かれ得る場所が合わない組 (research R16)。`src/ocg_card_db/ir/query.py`、`filters.py`
- [X] T077 照合の結果の順位付け (`rank.py`) と `ir match --context`、評価ケースの `context` / `expect_within` (research R16)。`src/ocg_card_db/ir/rank.py`、`cases.py`、`cli.py`、`tests/unit/ir/test_rank.py`
- [ ] T078 (任意) 素材として墓地へ送られること (S・X・L素材、手札からの素材) を照合の生む側に入れる (research R16「残る不足」)。LLM が素材の条件を読んで補えるため、T082 で必要と分かった場合に行う
- [ ] T079 (任意) 素材の組の制約 (「チューナーを含む」など) を召喚の可否の計算に入れる。T078 と同じ扱い
- [-] T080 目標から逆向きにたどる自動の探索 — 行わない (2026-11-26 運用者: 機械的に探せなくても、LLM が文脈を補いながら探せればよい)
- [X] T081 LLM が道具として使う `ir show` (カード名で効果表現を読みやすい形で示す: 効果ごとの種類・きっかけ・処理・制約・素材の条件・タグ) を加える
- [X] T082 (人) 答えを知らない LLM が検索・照合・`ir show` だけで、運用者のシナリオ (レイズ・ムーンと死者蘇生、エルフェンノーツとローラン・不知火、ハーピィアマゾネスのEXデッキとチューナーの供給元) に辿り着けるかを試す。辿れない箇所を、IR の不足・道具の不足・LLM の補いで済むものに分ける (結果は research R16)
- [X] T083 順位付けで文脈の制約 (`ir match --restrict カード名:効果番号`) に反するカードを下げる (research R16)。`src/ocg_card_db/ir/rank.py`
- [X] T084 LLM が道具を使うときの分析の観点をまとめる (制約、足りない条件から逆にたどる、チェーンと妨害、名前とテーマのつながり、繰り返し使える組、汎用カード)。`.claude/skills/synergy/lenses.md` (2026-11-28 にスキルへ移動)
- [X] T085 (人) T083・T084 の後、答えを知らない LLM で T082 の問いを試し直す
- [ ] T075 品質ゲートを実行する: `uv run ruff format`、`uv run ruff check`、`uv run mypy`、`uv run pytest` (憲章 II)

**Checkpoint**: 全カードに実行できるプロセスがそろい、パイロット集合で完了の条件を満たす

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: すぐに始められる
- **Foundational (Phase 2)**: Setup の後。すべてのストーリーを止める
- **US1 (Phase 3)**: Foundational の後
- **US2 (Phase 4)**: Foundational の後。評価器そのものは架空の正解データで作れる。実際の評価には US1 の抽出結果と US5 の正解データ (T050) が必要
- **US3 (Phase 5)**: Foundational の後。integration テスト (T042) は US1 の抽出結果が必要
- **US4 (Phase 6)**: US3 の T039・T040 (述語木と索引) の後
- **US5 (Phase 7)**: Foundational の後。実際のレビューには US1 の抽出結果が必要
- **Polish (Phase 8)**: T051〜T053 は US2・US3・US4 の後。T054 は T050 の後
- **Phase 9 (方針の転換)**: T060〜T063 のテストを先に書く。T064 → T065 → T066 → T067 (棚卸しから語彙の固定まで、モデルを呼ばない)。T068〜T070 は T067 と並行できる。T071・T072 は T067〜T070 の後。T073 は T071・T072 の後、T074 は T073 の後

### 人の作業を含むタスクの順序

T021 (汎用カードの確定) → T028 (3枚で実測) → T029 (全件抽出と改善) → T050 (正解データ) → T054 (受け入れ確認)

2026-11-25 以降: T066 (棚卸しの確認) → T067 (語彙の固定) → T071 (見本30枚) → T072 (抽出方法の比較) → T073 (パイロットの抽出と完了の条件) → T074 (全カードの判断)

### Within Each User Story

- テストを先に書き、失敗することを確かめてから実装する
- モデル → 処理 → CLI の順
- 各ストーリーの完了後に品質ゲート (T058 と同じ手順) を通してからコミットする

### Parallel Opportunities

- Phase 2: T003/T004、T007/T008、T010 は互いに並列にできる (T005 は T003 の後)
- US1: テスト T015〜T018 は並列にできる
- US2 と US3 は、Foundational の後なら並列に進められる (別ファイル。ただし `cli.py` への追加は順に行う)
- Phase 8: T055 と T056 は並列にできる

---

## Parallel Example: User Story 1

```bash
# US1 のテストをまとめて書く:
Task: "パイロット集合の解決のテスト in tests/unit/ir/test_pilot.py"
Task: "抽出器のテスト in tests/unit/ir/test_extractor.py"
Task: "自動検証のテスト in tests/unit/ir/test_validate.py"
Task: "抽出の流れのテスト in tests/unit/ir/test_pipeline.py"
```

## Parallel Example: Foundational

```bash
Task: "語彙の実装 in src/ocg_card_db/ir/vocab.py"
Task: "前処理の実装 in src/ocg_card_db/ir/preprocess.py"
Task: "DB の表の定義 in src/ocg_card_db/ir/schema.sql"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Phase 1: Setup
2. Phase 2: Foundational (語彙・型・前処理・格納)
3. Phase 3: US1 (抽出と格納)
4. **STOP and VALIDATE**: 3枚で実測し (T028)、全件を抽出して (T029)、要レビューの傾向を確認する

この時点で、効果表現の DB と状態の一覧が手に入る。精度の数値はまだないが、要レビューの理由から改善点が見える。

### Incremental Delivery

1. Setup + Foundational → 基盤
2. US1 → 抽出と格納 (MVP)
3. US2 → 精度の測定 (正解データは US5 の手順で作る)
4. US3 → 役割検索
5. US4 → 資源照合
6. US5 → レビューと正解データ
7. Polish → 評価ケースで受け入れ確認

### 運用者の作業時間の目安

- T021 汎用カードの確認: 1〜2時間
- T028・T029 抽出の確認と改善: 数時間 (待ち時間を除く)
- T050 正解データ約200枚: 20〜30時間 (最大の工数)
- T054 受け入れ確認と改善: 数時間〜数日

---

## Notes

- [P] = 別ファイルで、未完了のタスクに依存しない
- (人) = 運用者の作業を含む。AI は下書きと確認の補助を行う
- カードテキストの文章をリポジトリに入れない (正解データ、テスト、指示のテンプレートのいずれにも)
- 実際の `claude -p` 呼び出しは単体テストに含めない。利用枠を消費する作業 (T028、T029、T054) は実行前に運用者の確認を取る
