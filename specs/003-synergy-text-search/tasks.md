---

description: "テキスト検索とカードのプロパティによるシナジー探しのタスク一覧"
---

# Tasks: テキスト検索とカードのプロパティによるシナジー探し

**Input**: Design documents from `specs/003-synergy-text-search/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/cli.md, quickstart.md

**Tests**: 憲章 I (pytest による単体テスト、NON-NEGOTIABLE) により、全ての実装にテストタスクを含める。単体テストは
ローカルDBにも公式DBにも接続しない。DB から読む部分は薄く保ち、計算を純粋な関数として試す。

**Organization**: ユーザーストーリーごとに分ける。本機能は既存の実装を後から仕様に起こしたもので、作成済みの
タスクは `[X]`、残りの作業 (FR-050〜FR-056) は `[ ]` で示す。

## Format: `[ID] [P?] [Story] Description`

- **[P]**: 並列に実行できる (別ファイルで、未完了タスクに依存しない)
- **[Story]**: 対応するユーザーストーリー (US1〜US5)
- コード中のコメントと docstring は英語、CLI の利用者向けメッセージと文書は日本語 (憲章 III)

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: 依存関係を正す

- [X] T001 `pyproject.toml` の PyYAML を `[dependency-groups] dev` から `[project] dependencies` に移す (`src/ocg_card_db/decks.py` が実行時に `import yaml` するため。plan.md Constitution Check の Tooling Standards)。`types-pyyaml` は dev に残す。`uv lock` と `uv sync` を実行し、`uv run pytest` が通ることを確かめる

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: 全てのストーリーが使うカードの読み込みと、公開デッキの保存先

- [X] T002 `src/ocg_card_db/search.py` に `Card` (data-model.md Card) と、ローカルDBから全カードを読む `load_cards(conn)` を作る
- [X] T003 `src/ocg_card_db/public_decks.py` に公開デッキの 3 テーブルの `SCHEMA` を作る (data-model.md deck_trends・public_decks・public_deck_cards。`public_deck_cards.cid` には `cards` への外部キーを張らない)
- [X] T004 `src/ocg_card_db/cli.py` に `cards` と `decks` のサブコマンドの骨組みと、接続できないときの終了コード 3 を作る (contracts/cli.md 終了コード)

**Checkpoint**: `uv run ocg-card-db cards --help` と `decks --help` が動く

---

## Phase 3: User Story 1 - テキストとプロパティでカードを探して読む (Priority: P1) 🎯 MVP

**Goal**: 正規表現とプロパティでカードを探し、効果ごとに読める。タイミングを逃し得る効果とルール上の名前に印が付く

**Independent Test**: quickstart.md の 2 の各コマンドで、条件を全て満たすカードだけが示され、印が付く

### 作成済み

- [X] T005 [US1] `src/ocg_card_db/search.py` に `CardFilter` と `Range` (data-model.md CardFilter) と `search()` を作り、FR-001〜FR-003 の条件と組み合わせ (and / or) を実装する
- [X] T006 [US1] `src/ocg_card_db/search.py` に `split_effects()` と、任意の「時」の誘発効果の判定 (data-model.md Effect.timing_miss、FR-006) を作る
- [X] T007 [US1] `src/ocg_card_db/search.py` に `run_search` (当たった行だけ / `--full`、`--limit`、FR-004) と `run_show` (読みの見出し、`find_by_name` による空白・全角半角を無視した照合と候補の提示、FR-005) を作る
- [X] T008 [US1] `--name` / `--not-name` を読み (ルビ) にも当てる (FR-001)
- [X] T009 [US1] 不正な正規表現・範囲で終了コード 2 とエラーを出す (FR-007) — `src/ocg_card_db/cli.py` の `run_cards`
- [X] T010 [P] [US1] `tests/unit/test_search.py` に、条件の組み合わせ、範囲、タイミングの判定、名前の照合、読みの一致のテストを書く

### 残り: 件数の固定 (FR-050)

- [X] T011 [P] [US1] `tests/unit/test_search.py` に、`run_search` の出力の見出しの表示件数と、`- ` で始まる行の数が、当たった件数が `--limit` より多い・等しい・少ないの各場合に `min(当たった件数, limit)` に等しいことを確かめるテストを書く。`--adopted` などの採用例の絞り込みと組み合わせた場合も含める (research.md R1、SC-004)
- [X] T012 [US1] T011 が失敗すれば `src/ocg_card_db/search.py` の `run_search` を直す。成功すれば実装は変えない

### 残り: ルール上の名前 (FR-053)

- [X] T013 [P] [US1] `tests/unit/test_search.py` に、ルール上の名前の読み取りのテストを書く: 「このカード名はルール上「X」カードとしても扱う」「このカードはルール上「X」カードとしても扱う」「このカード名はルール上「X」として扱う」「このカードのカード名はルール上「X」としても扱う」「ルール上「X」カード、「Y」カードとしても扱う」(複数) を読み取り、`ルール上、このカードのレベルは１２として扱う` は読み取らない。ペンデュラム効果の中の文も読み取る (data-model.md RuleName.names・RuleName.also、research.md R4)
- [X] T014 [US1] `src/ocg_card_db/search.py` に `RuleName` (data-model.md RuleName.names・RuleName.also) と `rule_names(card) -> RuleName | None` を作る
- [X] T015 [US1] `src/ocg_card_db/search.py` の `_print_card` (search・deck の行) に `[ルール上「X」カードとしても扱う]` / `[ルール上「X」として扱う]` の印を、`run_show` に `ルール上の名前: 「X」カードとしても扱う` の行を加える (contracts/cli.md `cards search`・`cards show`)。`CardFilter` の名前の照合には使わない
- [X] T016 [P] [US1] `tests/unit/test_search.py` に、印と `show` の行が出ること、`--name X` では当たらないことのテストを書く

**Checkpoint**: User Story 1 が単独で動き、quickstart.md の 2 が期待どおり

---

## Phase 4: User Story 2 - 公開デッキの採用例を取り込み、カードに示す (Priority: P2)

**Goal**: 人気デッキランキングと公開デッキを取り込み、採用例を示す。測定のために指定したカードを隠し、共起を示す

**Independent Test**: quickstart.md の 3 と 5 で、採用例・共起が示され、隠したカードがどの出力にも採用例として現れない

### 作成済み

- [X] T017 [US2] `src/ocg_card_db/public_decks.py` に、ランキングの解析 `parse_trends`、デッキの検索と取得、`collect` (`--top`・`--per-category`・`--exclude-owner`・`--scan`・`--rank`、FR-010) と、`RateLimiter` による間隔 (FR-011) を作る
- [X] T018 [US2] `src/ocg_card_db/public_decks.py` の `save` で、同じデッキを消して入れ直し、ランキングを取り込んだ日ごとに保存する (data-model.md deck_trends.fetched_on・public_decks.cgid・public_decks.dno、FR-012)
- [X] T019 [US2] `src/ocg_card_db/public_decks.py` に `Adoption` と `load_adoption` (data-model.md Adoption) を作り、`src/ocg_card_db/search.py` の `_adoption_mark` で全てのテーマを省略せずに示す (FR-013)
- [X] T020 [US2] `src/ocg_card_db/search.py` の `run_search` に `--adopted` / `--not-adopted` / `--adopted-in` (FR-014) を、`run_trends` と `load_trends` (最新の `fetched_on`、FR-015) を作る
- [X] T021 [P] [US2] `tests/unit/test_public_decks.py` に、ランキングとデッキの解析、取り込みの条件、採用例の要約のテストを書く

### 残り: 採用例を隠す (FR-051)

- [X] T022 [P] [US2] `tests/unit/test_public_decks.py` に、隠す処理のテストを書く: 名前の文字列 (改行・カンマ・「、」区切り) を `find_by_name` と同じ照合でカードに解決し、解決できない名前を返すこと。隠したカードが採用例の対応、ランキングの主な採用カード、共起の対象と結果から除かれること (data-model.md Adoption の「隠す」、research.md R2)
- [X] T023 [US2] `src/ocg_card_db/public_decks.py` に `parse_hidden(value: str, cards) -> tuple[set[int], list[str]]` と、採用例の対応・ランキングから cid を除く関数を作る
- [X] T024 [US2] `src/ocg_card_db/cli.py` の `run_cards` で、`load_env_file()` の後に `OCG_HIDE_ADOPTION` を読み、全ての `cards` コマンドに隠した結果を渡す。解決できない名前は標準エラーに警告し、隠したことは標準出力に出さない (contracts/cli.md 環境変数)
- [X] T025 [P] [US2] `tests/unit/test_cli.py` に、`OCG_HIDE_ADOPTION` を設定したときに `cards show` が `[採用例なし]` を示すこと、標準出力に隠した旨が出ないことのテストを、DB の読み込みを差し替えて書く

### 残り: デッキ単位の共起 (FR-052)

- [X] T026 [P] [US2] `tests/unit/test_public_decks.py` に、共起の集計のテストを書く: 対象を含むデッキ数 N、各カードのデッキ数 n とテーマの内訳、`--section` の絞り込み、対象自身と隠したカードの除外、並び (n の多い順、同数は新しい順)、対象を含むデッキがないとき N = 0 (data-model.md Cooccurrence の各項目)
- [X] T027 [US2] `src/ocg_card_db/public_decks.py` に、公開デッキの中身を読む `load_deck_cards(conn)` と、純粋な関数 `cooccurrence(deck_cards, target_cid, section, hidden) -> Cooccurrence` を作る (data-model.md Cooccurrence)
- [X] T028 [US2] `src/ocg_card_db/cli.py` に `cards cooccur 名前 [--section main|extra|side] [--limit N]` を、`src/ocg_card_db/search.py` に `run_cooccur` を加え、contracts/cli.md `cards cooccur` の出力と終了コード (見つからない名前は 2、取り込んでいなければ 2、0 件は 0) にする
- [X] T029 [P] [US2] `tests/unit/test_cli.py` に `cards cooccur` の引数の解析 (`--section` の値の検証、`--limit` の既定 30) のテストを書く

**Checkpoint**: quickstart.md の 3 と 5 が期待どおり

---

## Phase 5: User Story 3 - デッキレシピを読み込んで中身を確かめる (Priority: P2)

**Goal**: YAML と保存した HTML のレシピを読み、カード・枚数・プロパティ・採用例を示す

**Independent Test**: quickstart.md の 4

- [X] T030 [US3] `src/ocg_card_db/decks.py` に `Deck`、`load_deck` (YAML と HTML)、`parse_deck_html` を作る (FR-020)
- [X] T031 [US3] `src/ocg_card_db/search.py` に `run_deck` を作り、ローカルDBにないカードを `(ローカルDBにない)` と示す
- [X] T032 [P] [US3] `tests/unit/test_decks.py` に、YAML と HTML の読み込みのテストを書く

**Checkpoint**: User Story 3 が単独で動く (ルール上の名前の印は T015 で `run_deck` にも付く)

---

## Phase 6: User Story 4 - スキルとして問いに答える (Priority: P3)

**Goal**: スキルの文書が道具と一致し、新しい道具の使い方を含む

**Independent Test**: reference.md の全てのオプションと例が文書どおりに動く (SC-003)

- [X] T033 [US4] `.claude/skills/synergy/SKILL.md` に目的・問いの型 A〜D の手順・答え方を、`.claude/skills/synergy/lenses.md` に分析の観点を書く (FR-030)
- [X] T034 [US4] `.claude/skills/synergy/reference.md` に、作成済みの道具の使い方を書く
- [X] T035 [US4] `.claude/skills/synergy/reference.md` に、`cards cooccur` の使い方 (採用率ではないこと、隠したカードは出ないこと)、ルール上の名前の印、出力を `head` などで切ると件数が減って見えること (research.md R1) を加える。`OCG_HIDE_ADOPTION` はエージェント向けの文書に書かない (測定の条件を知らせないため)
- [X] T036 [US4] `.claude/skills/synergy/SKILL.md` の進め方に、共起の使い方 (主役のカードを使うデッキが他に何を入れているかを見る。採用例と同じく、足すべき理由にはならない) を加える
- [X] T037 [US4] `.claude/skills/synergy/reference.md` の全ての例を実行し、contracts/cli.md と文書どおりに動くことを確かめる (FR-031、SC-003)。違いがあれば文書か道具を直す

**Checkpoint**: スキルの文書と道具が一致している

---

## Phase 7: User Story 5 - シナジー探しの質を測る (Priority: P3)

**Goal**: 型 A〜D の全てにシナリオがあり、新しい道具と隠す条件で測り直した記録がある

**Independent Test**: quickstart.md の 6 で 1 問を実行し、記録が残る

- [X] T038 [US5] `evals/synergy/scenarios.yaml` と `evals/synergy/decks/` に、型 A・B・C・D のシナリオ 6 問とレシピを置く (FR-040)
- [X] T039 [US5] `evals/synergy/runs/` に M3・M4・M5 の記録を残す (FR-041)
- [ ] T040 [US5] 運用者から型 C (縛りの下のEXデッキ) のシナリオを受け取り、`evals/synergy/scenarios.yaml` と `evals/synergy/decks/` に既存の形式で加える (FR-054、SC-006)。**運用者の提供待ち**
- [ ] T041 [US5] quickstart.md の 6 の手順で全問を測り直し、`evals/synergy/runs/<日付>-m6.md` に M5 と同じ項目で記録する。`OCG_HIDE_ADOPTION` に抜いたカードを設定し、終わったら `.env` から消す (FR-055、research.md R6)。T022〜T037 の後に行う。T040 が済んでいればその問いも含める

**Checkpoint**: M6 の記録がある

---

## Phase 8: Polish & Cross-Cutting Concerns

- [X] T042 `docs/strategy/synergy-agent.md` を確定させる: IR の道具の記述を作成済みの道具 (`cards search/show/deck/trends/cooccur`、`decks fetch`) に置き換え、状態を「確定 (2026-12-01、specs/003-synergy-text-search に対応)」にし、MCP サーバーを作らない判断と理由 (1回の呼び出しが 0.6 秒前後) を記す (FR-056、research.md R7、SC-007)
- [X] T043 [P] `README.md` に `cards` と `decks` のコマンドの概要と、詳しい使い方 (contracts/cli.md、`.claude/skills/synergy/reference.md`) への案内を加える
- [X] T044 品質ゲートを実行する: `uv run ruff format`、`uv run ruff check src tests`、`uv run mypy`、`uv run pytest` (憲章 II)。全て成功させてからコミットする
- [X] T045 quickstart.md の 1〜5 を実行し、期待どおりであることを確かめる (SC-001〜SC-005) (2026-12-02: `decks fetch` の再実行は公式DBへのアクセスが数十分かかるので省き、取り込み済みのデータで 3・5 を確かめた)

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (T001)**: すぐに始められる
- **Foundational (T002〜T004)**: 作成済み
- **US1 (T011〜T016)**・**US2 (T022〜T029)**: T001 の後、互いに独立して進められる。ただし T015 と T028 はどちらも `src/ocg_card_db/search.py` を変えるので、同時に進めるときは片方ずつ入れる
- **US3**: 作成済み (T015 の印が `run_deck` にも効く)
- **US4 (T035〜T037)**: T015・T028 の後 (新しい道具の振る舞いを文書にするため)
- **US5**: T040 は運用者の提供次第でいつでも。T041 は US1・US2・US4 の後
- **Polish**: T042・T043 はいつでも。T044・T045 は最後

### Within Each User Story

- テスト (T011、T013、T022、T026) を先に書き、失敗することを確かめてから実装する
- 純粋な関数 (T014、T023、T027) → CLI への接続 (T015、T024、T028) の順

## Parallel Opportunities

```text
# T001 の後、別ファイルのテストを同時に書ける
T011, T013 (tests/unit/test_search.py) と T022, T026 (tests/unit/test_public_decks.py)

# 実装は search.py 系と public_decks.py 系に分けて進められる
search.py:       T012 → T014 → T015
public_decks.py: T023 → T027
cli.py:          T024 → T028 (両方が終わってから)
```

## Implementation Strategy

### MVP First (User Story 1)

1. T001 (依存の修正)
2. T011〜T016 (件数の固定、ルール上の名前)
3. 品質ゲート (T044) を通し、コミットする

### Incremental Delivery

1. US1 → コミット
2. US2 の隠す処理 (T022〜T025) → コミット (測定の前提)
3. US2 の共起 (T026〜T029) → コミット
4. US4 の文書 (T035〜T037) → コミット
5. Polish の T042・T043 → コミットし、main へのマージを判断する
6. US5 の T040・T041 (測定) は main へのマージの後でも、本仕様の残りの作業として続けられる
   (受け入れ条件は記録が残ることだけ)

## Notes

- 作成済み `[X]` のタスクは、既存のコミット (c9d4f95 まで) の内容を記録したもの
- `OCG_HIDE_ADOPTION` はエージェントに知らせない (スキルの文書に書かない)
- 採用例と共起は順位付けに使わない (FR-016、メモリの方針「コピー以外の選択肢」)
