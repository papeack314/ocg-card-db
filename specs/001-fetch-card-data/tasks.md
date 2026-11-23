---

description: "公式カードデータの取得と正規化格納の実装タスク一覧"
---

# Tasks: 公式カードデータの取得と正規化格納

**Input**: Design documents from `specs/001-fetch-card-data/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/cli.md, quickstart.md

**Tests**: 憲章 I (pytest による単体テスト、NON-NEGOTIABLE) により、すべての実装にテストタスクを含める。単体テストは外部ネットワークと DB に依存しない。実 DB を使うテストは `@pytest.mark.integration` を付け、既定の実行から除外する。

**Organization**: ユーザーストーリーごとに分け、それぞれを独立して実装・テストできるようにする。

## Format: `[ID] [P?] [Story] Description`

- **[P]**: 並列に実行できる (別ファイルで、未完了タスクに依存しない)
- **[Story]**: 対応するユーザーストーリー (US1, US2, US3)
- 説明には正確なファイルパスを含める

## Path Conventions

- 単一プロジェクト: `src/ocg_card_db/`、`tests/` (リポジトリルート基準)
- コード中のコメントと docstring は英語、CLI の利用者向けメッセージは日本語で書く (憲章 III)

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: 依存関係、ツールの設定、ローカルDBの定義

- [X] T001 `pyproject.toml` の依存関係を整理する。`ruff` を `[project.dependencies]` から `[dependency-groups] dev` に移す (plan.md Constitution Check の「要修正」)。`psycopg2-binary` を `psycopg[binary]>=3.2` に置き換え、`rich` を追加する。dev に `types-requests` を追加し、`uv lock` と `uv sync` を実行する
- [X] T002 `pyproject.toml` にツールの設定を追加する: `[tool.ruff]` (`target-version = "py314"`, `line-length = 100`, `select = ["E","F","W","I","B","UP","SIM","RUF"]`)、`[tool.mypy]` (`strict = true`, `files = ["src", "tests"]`)、`[tool.pytest.ini_options]` (`testpaths = ["tests"]`, `markers = ["integration: requires DATABASE_URL"]`, `addopts = "-m 'not integration'"`)
- [X] T003 [P] `compose.yaml` を作る。サービス `db` に `postgres:17` を使い、`POSTGRES_USER/PASSWORD/DB` は `.env` から読む (既定値 `ocg` / `ocg` / `ocg_card_db`)。ポートは `127.0.0.1:5432:5432` だけに公開し、名前付きボリューム `pgdata:/var/lib/postgresql/data`、`pg_isready` の healthcheck、`restart: unless-stopped` を設定する (research.md R7)
- [X] T004 [P] `.env.example` を作る (`POSTGRES_USER=ocg`, `POSTGRES_PASSWORD=ocg`, `POSTGRES_DB=ocg_card_db`, `DATABASE_URL=postgresql://ocg:ocg@127.0.0.1:5432/ocg_card_db`)。`.gitignore` に `.env` と `data/` があることを確かめ、なければ追加する (research.md R11)
- [X] T005 [P] テストの骨組みを作る: `tests/__init__.py`、`tests/unit/__init__.py`、`tests/integration/__init__.py`、`tests/conftest.py` (フィクスチャ HTML を読む `load_fixture(name: str) -> str` を定義する)、`tests/fixtures/` ディレクトリ

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: すべてのストーリーが使うドメインモデル、マスタ、レート制御

**⚠️ CRITICAL**: このフェーズが終わるまで、ユーザーストーリーの作業は始めない

- [X] T006 [P] `src/ocg_card_db/models.py` に、不変の `@dataclass(frozen=True, slots=True)` として `ParsedCard`、`ParsedMonster`、`ParsedPage`、`SyncResult` を定義する。型とフィールドは data-model.md「アプリケーション内部モデル」に従う (`ParsedCard.card_type` と `SyncResult.stop_reason` は `Literal`)。`ParsedCard` の正規化 JSON (キー順) の SHA-256 を返す `content_hash(card: ParsedCard) -> str` も定義する (data-model.md `cards.content_hash`)
- [X] T007 [P] `src/ocg_card_db/masters.py` に、区分名 → ID の対応表 `CARD_TYPES`、`ATTRIBUTES`、`SPECIES`、`MONSTER_TYPES`、`SPELL_TRAP_EFFECTS`、`LINK_DIRECTIONS` を `Mapping[str, int]` として定義する。値は data-model.md「区分マスタ」の表と同じにする。テンキーの数字 → 向きの名称の対応 `LINK_DIGIT_TO_DIRECTION` と、未知の名称で `UnknownMasterValueError` を送出する `lookup(table, name) -> int` も定義する (research.md R6)
- [X] T008 [P] `tests/unit/test_masters.py`: 各マスタの件数と代表値 (例: `ATTRIBUTES["闇属性"] == 12`, `LINK_DIRECTIONS["右上"] == 9`) を確かめる。未知の名称で `UnknownMasterValueError` が出ることも確かめる
- [X] T009 [P] `src/ocg_card_db/rate_limit.py` に `RateLimiter(min_interval: float, clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep)` を作る。`wait()` は前回の `wait()` から `min_interval` が経っていなければ、残りの時間だけ sleep する。初回は待たない (research.md R3)
- [X] T010 [P] `tests/unit/test_rate_limit.py`: 偽の時計と sleep を使い、(a) 初回は待たない、(b) 経過時間が不足していれば差分だけ待つ、(c) 十分経っていれば待たない、(d) 連続して呼んでも呼び出し間隔が常に `min_interval` 以上になる (SC-006)、を確かめる
- [X] T011 `tests/unit/test_models.py`: `content_hash` が同じ内容なら同じ値、1項目でも違えば異なる値になること、64桁の16進数であることを確かめる

**Checkpoint**: モデル、マスタ、レート制御がそろい、`uv run pytest` が通る

---

## Phase 3: User Story 1 - 全カードの初回取り込み (Priority: P1) 🎯 MVP

**Goal**: 空のローカルDBに対して `ocg-card-db fetch --full` を実行すると、公式DBの全カードが正規化されて格納され、進捗とサマリが表示される

**Independent Test**: quickstart.md の手順3 (`--max-pages 1` で100件が入る) と手順5 (`--full` で件数が公式DBと一致する) と手順6 (検索結果が一致する)

### フィクスチャ (US1)

- [X] T012 [US1] 公式DBの一覧ページの HTML を、手作業で一度だけ取得してフィクスチャを作る。research.md R1 の検索条件 (`sort=21`, `rp=100`) を使い、リクエストの間は3秒以上あける。`tests/fixtures/` に保存するファイル:
  - `list_page.html`: 次のカード種別の代表行を各1行以上含む抜粋 — 通常モンスター、効果モンスター、融合、儀式、シンクロ (チューナーを含む)、エクシーズ、ペンデュラム (スケールとペンデュラム効果あり)、リンク (複数マーカー)、攻撃力・守備力が「?」のモンスター、通常/速攻/永続/装備/フィールド/儀式の魔法、通常/永続/カウンターの罠。全体件数「N件」の表示部分も残す
  - `list_empty.html`: 該当なしの応答 (最終ページの次のページ)
  - `session_expired.html`: カード行がなく、該当なしの表示もない応答 (トップページなど)
  - `list_unknown_species.html`: `list_page.html` の1行の種族を、架空の「テスト族」に書き換えたもの

### Tests for User Story 1 ⚠️

> **NOTE: 先にテストを書き、実装前に失敗することを確かめる**

- [X] T013 [P] [US1] `tests/unit/test_parser.py`: `list_page.html` を `parse_page` に通し、次を確かめる:
  - `total_count` が表示どおりであること
  - 魔法・罠の `spell_trap_effect` が正しく、効果分類の表示がない魔法は「通常」になること (data-model.md `cards.spell_trap_effect_id`)
  - エクシーズは `rank` だけ、リンクは `link` だけが値を持つこと (data-model.md `monsters.level` / `monsters.rank` / `monsters.link`)
  - リンクマーカーの数が `link` と一致すること (data-model.md `card_link_markers.direction_id`)
  - 「?」の攻撃力・守備力が `atk=None, atk_raw="?"` になり、リンクは `def_=None, def_raw=None` になること (data-model.md `monsters.atk` / `monsters.atk_raw` / `monsters.def` / `monsters.def_raw`)
  - ペンデュラムのスケールとテキストが取れていること (data-model.md `monsters.pendulum_scale` / `monsters.pendulum_text`)
  - `<br>` が改行に、`<hr>` が除去されていること (data-model.md `cards.text`)
  - `monster_types` が出現順で取れていること (data-model.md `card_monster_types.monster_type_id`)
  - `list_empty.html` は `cards=()` になること
  - `list_unknown_species.html` は `CardParseError` を送出し、メッセージに `cid` とカード名を含むこと (FR-015)
- [X] T014 [P] [US1] `tests/unit/test_client.py`: `requests.Session` を偽のアダプタ (または `unittest.mock`) で置き換えて、次を確かめる:
  - 初回に Cookie 確立 → `sess=1` → (2ページ目以降は) `sess=2&page=N` の順でリクエストすること
  - すべてのリクエストの前に `RateLimiter.wait()` が呼ばれること
  - 5xx、429、タイムアウトで最大3回再試行し、上限に達したらページ番号を含む `FetchError` を送出すること
  - 404 などの 4xx は再試行せず `FetchError` になること
  - `session_expired.html` が返ったらセッションを作り直して同じページを取り直すこと (research.md R2, R3)
- [X] T015 [P] [US1] `tests/unit/test_sync.py` (全件モード部分): 偽の `PageSource` (ページ番号 → `ParsedPage`) と `InMemoryCardRepository` を使い、次を確かめる:
  - `full=True` で全ページを取り込み `stop_reason="completed"` になること
  - `max_pages` で `page_limit` になること
  - 2回目の実行では `inserted=0`、`unchanged=全件` になること (FR-013)
  - 内容が変わったカードは `updated` と数えること
  - 同じ実行の中で重複した `cid` は `skipped_duplicates` と数えること
  - 解析エラーのページはコミットされず `stop_reason="error"` になること (FR-014)
  - 進捗コールバックがページごとに呼ばれること
- [X] T016 [P] [US1] `tests/unit/test_cli.py`: 次を確かめる:
  - `--interval 0.5` が終了コード2になること (FR-005)
  - `DATABASE_URL` も `--database-url` もない場合に終了コード2になること (FR-018)
  - DB に接続できない場合に終了コード3になり、`OfficialDbClient` が一度も生成されないこと
  - 正常終了時、サマリの形式が contracts/cli.md に一致すること
  - `KeyboardInterrupt` で終了コード130になり、サマリが出力されること
  - DB 接続、クライアント、`sync.run` はモックに置き換える
- [X] T017 [P] [US1] `tests/integration/test_postgres_repository.py` (`@pytest.mark.integration`、`DATABASE_URL` がなければ skip): 次を確かめる:
  - スキーマを2回適用してもエラーにならないこと (FR-019)
  - モンスター、魔法、リンクの upsert と再 upsert で行数が変わらないこと
  - `content_hash` が変わった場合に子表が入れ替わること
  - 制約違反 (例: モンスターに `spell_trap_effect_id` を入れる) でページ全体がロールバックされること
  - `existing_cids` が正しい集合を返すこと

### Implementation for User Story 1

- [X] T018 [US1] `src/ocg_card_db/schema.sql` を書く。`CREATE TABLE IF NOT EXISTS` で6つのマスタ表を作り、`INSERT ... ON CONFLICT DO NOTHING` で値を投入する (data-model.md「区分マスタ」: `card_types`, `attributes`, `species`, `monster_types`, `spell_trap_effects`, `link_directions` の `id` / `name`)。次に以下を作る:
  - `cards` (data-model.md `cards.cid`, `cards.name`, `cards.ruby`, `cards.card_type_id`, `cards.text`, `cards.spell_trap_effect_id`, `cards.content_hash`, `cards.first_fetched_at`, `cards.updated_at`、および CHECK 制約)
  - `monsters` (data-model.md `monsters.cid`, `monsters.attribute_id`, `monsters.species_id`, `monsters.level`, `monsters.rank`, `monsters.link`, `monsters.atk`, `monsters.def`, `monsters.atk_raw`, `monsters.def_raw`, `monsters.pendulum_scale`, `monsters.pendulum_text`、および制約)
  - `card_monster_types` (data-model.md `card_monster_types.cid`, `card_monster_types.monster_type_id`)
  - `card_link_markers` (data-model.md `card_link_markers.cid`, `card_link_markers.direction_id`)
  - data-model.md に記載の各インデックス

  マスタの値は `src/ocg_card_db/masters.py` (T007) と一致させる
- [X] T019 [US1] `src/ocg_card_db/parser.py` に `parse_page(html: str) -> ParsedPage` と `CardParseError` を実装する。抽出規則は research.md R4 (試作 `feature-exp/fetch-data:src/ocg_card_db/parse.py` の `parse_row` を参考に) に従う。区分名は `masters.lookup` で存在を確かめる。リンクマーカーの数と `link` が一致しなければ `CardParseError` にする (data-model.md `card_link_markers` の検証規則)。カード行もなく該当なしの表示もない場合は `SessionExpiredError` を送出する (research.md R2)。T013 を通す
- [X] T020 [US1] `src/ocg_card_db/client.py` に `OfficialDbClient(rate_limiter, session_factory=requests.Session, max_retries=3, timeout=30.0)` を実装する。メソッド `fetch_page(page: int) -> str` は Cookie 確立、検索開始 (`sess=1`)、ページ送り (`sess=2`)、再試行 (待ち時間は `interval × 2^n`)、セッション回復、`FetchError` を扱う。検索条件の定数は research.md R1 に従う。`User-Agent` と `Accept-Language: ja` を付ける。T014 を通す
- [X] T021 [US1] `src/ocg_card_db/repository.py` に `CardRepository` プロトコル (`apply_schema()`, `existing_cids(cids) -> set[int]`, `upsert_page(cards) -> UpsertCounts`) を定義する。`PostgresCardRepository(conn: psycopg.Connection)` も実装する:
  - `apply_schema` は `importlib.resources` で `schema.sql` を読んで実行する
  - `upsert_page` は1トランザクションで、`content_hash` が同じなら書き込みを省き、異なるか新規なら `cards`/`monsters` を upsert して子表を削除・再投入する。`updated_at` は内容が変わったときだけ更新する (data-model.md `cards.updated_at`, `cards.first_fetched_at`, `cards.content_hash`)
  - 名称 → ID の変換は `masters` を使う

  T017 を通す
- [X] T022 [US1] `tests/unit/fakes.py` (テスト用) に `InMemoryCardRepository` (`CardRepository` の実装。`content_hash` で新規/更新/変更なしを判定し、`fail_on_cid` を指定するとそのページをロールバックする) と `FakePageSource` を作る
- [X] T023 [US1] `src/ocg_card_db/sync.py` に `run(source: PageSource, parse: Callable[[str], ParsedPage], repo: CardRepository, *, full: bool, max_pages: int | None, on_progress: ProgressCallback) -> SyncResult` を実装する。ページごとに取得 → 解析 → 同じ実行内の重複の除去 → `upsert_page` の順で処理し、全体件数から全ページ数を計算し、カード行0件のページで `completed` とする (plan.md Design Notes)。この段階では `full=True` の経路と `page_limit`、`error` の停止理由を実装する。T015 を通す
- [X] T024 [US1] `src/ocg_card_db/progress.py` に、rich `Progress` を使った `RichProgress` (表示: ページ 現在/全体、カード件数、割合、経過時間、残り時間の目安。全体件数が不明なら総数なし。出力は標準エラー出力) と、端末でない場合や `--no-progress` 用の `LineProgress` (1ページ1行のログ) を実装する。終了時のサマリを出す `print_summary(result: SyncResult)` も実装する。形式は contracts/cli.md、出力は標準出力 (FR-008, FR-009, research.md R10)
- [X] T025 [US1] `src/ocg_card_db/cli.py` に argparse のサブコマンド `fetch` を実装する。オプションは contracts/cli.md のとおり (`--full`, `--interval` (≥1.0), `--max-pages` (≥1), `--database-url`, `--no-progress`)。処理の順序:
  1. 接続文字列を解決する (なければ終了コード2)
  2. `psycopg.connect` と `apply_schema` (失敗したら終了コード3。公式DBには触れない)
  3. `OfficialDbClient` を生成して `sync.run` を呼ぶ
  4. サマリを出し、終了コード0/1/130で終わる

  `src/ocg_card_db/__init__.py` の `main()` を `cli.main()` に委譲する。T016 を通す

**Checkpoint**: `uv run pytest` が通る。quickstart.md の手順3、5、6が成功する (US1 は単独で使える)

---

## Phase 4: User Story 2 - 差分取り込みによる最新化 (Priority: P2)

**Goal**: 通常モード (`--full` なし) では、既存カードを含むページで取得を止め、新しいカードだけを短時間で追加する

**Independent Test**: quickstart.md の手順4 (変化がなければ1ページで `reached_existing`、`新規: 0`。5枚削除した後なら `新規: 5`)

### Tests for User Story 2 ⚠️

- [X] T026 [P] [US2] `tests/unit/test_sync.py` に通常モードのテストを追加する:
  - (a) 空の DB では全件モードと同じく最後まで取り込むこと
  - (b) 1ページ目に既存カードがあれば、そのページを upsert して `reached_existing` で止まり、2ページ目を取得しないこと
  - (c) 新規カードが2ページ目の途中まで続く場合に、2ページ目で止まること
  - (d) 既存カードの後ろにある同じページの新規カードも格納されること (research.md R5)
  - (e) 取得したページ数が想定どおりであること (SC-004, SC-005)
- [X] T027 [P] [US2] `tests/unit/test_cli.py` に、`--full` の有無が `sync.run(full=...)` に渡ることと、`reached_existing` のサマリ表示 (停止理由のラベル「既存カードに到達」) のテストを追加する

### Implementation for User Story 2

- [X] T028 [US2] `src/ocg_card_db/sync.py` に通常モードを実装する。各ページで `repo.existing_cids` を照会し、ページ内の全カードを upsert した後、既存カードが1枚でもあれば `stop_reason="reached_existing"` で終える (research.md R5)。T026 を通す
- [X] T029 [US2] `src/ocg_card_db/progress.py` の `print_summary` で、停止理由 `reached_existing` / `completed` / `page_limit` / `error` を日本語のラベル付きで出す (contracts/cli.md「出力」)。T027 を通す

**Checkpoint**: US1 と US2 がともに動く。quickstart.md の手順4が成功する

---

## Phase 5: User Story 3 - ローカルDBの起動と永続化 (Priority: P3)

**Goal**: 運用者が手順書だけを頼りにローカルDBを起動・停止でき、再起動してもデータが残る

**Independent Test**: quickstart.md の手順1 (10分以内に起動できる) と手順7 (`down` → `up` で件数が変わらない)

### Tests for User Story 3 ⚠️

- [X] T030 [P] [US3] `tests/unit/test_compose.py`: `compose.yaml` を YAML として読み (dev 依存に `pyyaml` と `types-PyYAML` を追加する)、次を確かめる (FR-016, FR-017):
  - `db` サービスが `pgdata` という名前付きボリュームを `/var/lib/postgresql/data` にマウントしていること
  - ポートが `127.0.0.1` だけに公開されていること
  - healthcheck が定義されていること

### Implementation for User Story 3

- [X] T031 [US3] `README.md` に運用手順を書く (日本語):
  - セットアップ (`uv sync`, `cp .env.example .env`, `docker compose up -d --wait`)
  - 取り込み (`uv run --env-file .env ocg-card-db fetch [--full]`、オプションは contracts/cli.md へのリンク)
  - 停止と再起動 (`docker compose down` ではデータが残り、`docker compose down -v` で消えること)
  - 初回の取り込みが中断した場合は `--full` で再実行すること (spec.md Edge Cases)
  - 品質ゲート
- [X] T032 [US3] quickstart.md の手順1と手順7を実際に実行し、データが永続化されることを確かめる。結果 (件数) を PR の説明に記録する

**Checkpoint**: 全ストーリーが独立して動く

---

## Phase 6: Polish & Cross-Cutting Concerns

- [X] T033 [P] 試作に残っていた `data/raw/` などの不要なディレクトリが、リポジトリに含まれていないことを確かめる (`.gitignore` の `data/`)
- [ ] T034 quickstart.md の手順2〜8をすべて実行する。手順6では SC-003 の検索10パターン (属性、種族、レベル/ランク/リンク、モンスター種別、攻撃力・守備力の範囲、リンクマーカー、魔法・罠の効果分類の組み合わせ) を公式DBと突き合わせ、SC-002 (無作為の50枚で全項目一致) も確かめる。差異があれば `tests/fixtures/` に回帰用の行を足し、parser を修正する
- [X] T035 品質ゲートを実行する (憲章 II): `uv run ruff format` → `uv run ruff check` → `uv run mypy` → `uv run pytest` がすべて成功することを確かめる。抑制コメント (`# type: ignore`, `# noqa`) には理由を付けて最小限にとどめる

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: 依存なし。T001 → T002 の順に行い、T003〜T005 は並列にできる
- **Foundational (Phase 2)**: Setup の完了に依存する。全ストーリーの前提になる
- **US1 (Phase 3)**: Foundational の完了に依存する。MVP
- **US2 (Phase 4)**: US1 の `sync.py` (T023)、`progress.py` (T024)、`cli.py` (T025) に依存する。通常モードは同じループの分岐として足す
- **US3 (Phase 5)**: Setup の T003 と T004 だけに依存する。T030 と T031 は US1 と並列にできる。T032 の実機確認だけは US1 の完了後に行う
- **Polish (Phase 6)**: 全ストーリーの完了に依存する

### Within User Story 1

```text
T012 (fixtures) ─┬→ T013 → T019 (parser)
                 └→ T014 → T020 (client)
T018 (schema) → T017 → T021 (repository)
T022 (fakes) → T015 → T023 (sync) → T024 (progress) → T016 → T025 (cli)
```

### Parallel Opportunities

- Phase 1: T003、T004、T005
- Phase 2: T006、T007、T009 (と各テスト T008、T010)
- US1 のテスト: T013、T014、T015、T016、T017 は別ファイルなので並列に書ける
- US1 の実装: T019 (parser)、T020 (client)、T021 (repository) は互いに独立している
- US3 の T030 と T031 は、US1 と並列に進められる

---

## Parallel Example: User Story 1

```bash
# フィクスチャ (T012) と schema (T018) ができたら、テストをまとめて書く:
Task: "T013 tests/unit/test_parser.py"
Task: "T014 tests/unit/test_client.py"
Task: "T017 tests/integration/test_postgres_repository.py"

# 互いに依存しない部品をまとめて実装する:
Task: "T019 src/ocg_card_db/parser.py"
Task: "T020 src/ocg_card_db/client.py"
Task: "T021 src/ocg_card_db/repository.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Phase 1 と Phase 2 を終える
2. Phase 3 (US1) を終える。`--full` と `--max-pages` で全件を取り込めるようになる
3. **STOP and VALIDATE**: quickstart.md の手順3、5、6を確かめる
4. この時点で、AI 検索の土台になるデータはそろう (最新化は全件モードで代用できる)

### Incremental Delivery

1. US1 → 全件取り込み (MVP)
2. US2 → 差分取り込みで、日々の最新化が数秒〜1分になる
3. US3 → 手順書と永続化の確認で、運用者に引き継げる状態になる
4. 各段階の終わりに品質ゲート (T035 と同じ手順) を通してからコミットする

---

## Notes

- [P] は別ファイルで、依存のないタスク
- 各タスクのコミット前に、`ruff format` → `ruff check` → `mypy` → `pytest` を通す (憲章 II)
- 公式DBへのアクセスは T012 (フィクスチャの取得) と quickstart の実行時だけに限る。単体テストからは決してアクセスしない
- 試作のコードは参考にとどめ、そのまま移植しない (plan.md Structure Decision)
