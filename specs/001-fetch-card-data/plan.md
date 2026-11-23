# Implementation Plan: 公式カードデータの取得と正規化格納

**Branch**: `feature/fetch-cards` | **Date**: 2026-11-23 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/001-fetch-card-data/spec.md`

## Summary

遊戯王OCG公式カードデータベースの検索結果一覧を発売日の新しい順に取得し、PostgreSQL に正規化して格納する
CLI コマンド `ocg-card-db fetch` を作る。

- **取得**: 公式DBのセッション仕様に合わせた HTTP クライアントで取得する。最小間隔 (既定3秒) のレート制御、指数バックオフでの再試行、セッション切れからの回復を備える。
- **解析**: 1ページ100件の一覧 HTML を、型付きのデータクラスに変換する純粋関数として実装する。
- **格納**: 1ページを1トランザクションとして upsert し、`content_hash` で新規・更新・変更なしを数える。
- **停止**: 通常モードでは、既存カードを含むページで停止する。`--full` を付けると全件を走査する。
- **表示**: rich で進捗バーと終了時のサマリを出す。
- **環境**: PostgreSQL は docker compose で起動し、名前付きボリュームでデータを永続化する。

試作 (`feature-exp/fetch-data`) では取得 → JSONL → 投入の3段階だったが、これを1コマンドにまとめ、各段階を差し替え可能な部品に分けてテストする。

## Technical Context

**Language/Version**: Python 3.14 (`requires-python = ">=3.14"`, uv で管理)

**Primary Dependencies**: requests (HTTP)、beautifulsoup4 (HTML 解析)、psycopg[binary] 3 (PostgreSQL ドライバ)、rich (進捗表示)、python-dotenv (`.env` の読み込み)。CLI は標準ライブラリの argparse を使う。

**Storage**: PostgreSQL 17 (docker compose、名前付きボリューム `pgdata`)

**Testing**: pytest (単体テストは既定で実行し、外部 I/O なし)。`integration` マーカーの結合テストは任意で実行する。

**Target Platform**: 開発者のローカル環境 (Linux / WSL2 / macOS、Docker が使えること)

**Project Type**: CLI (単一の Python パッケージ)

**Performance Goals**: 全件 (約1.4万件、約140ページ) をリクエスト間隔3秒で約10分以内に取得する。変化がない場合の差分取り込みは1ページで終わり、1分以内に完了する (SC-004)。

**Constraints**: 公式DBへのリクエスト間隔は1.0秒以上 (既定3.0秒)。単体テストはネットワークと DB に依存しない (憲章 I)。接続情報はコードに埋め込まない (FR-018)。

**Scale/Scope**: カード約1.4万件。年に数百件のペースで増える。利用者は運用者1人で、同時実行は想定しない。

未解決の NEEDS CLARIFICATION はない。技術選定の判断は [research.md](./research.md) に記録した。

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| 原則 | 判定 | 根拠 |
|------|------|------|
| I. pytest による単体テスト | ✅ 適合 | 解析、レート制御、再試行、停止判定、CLI 引数をそれぞれ単体テストする。HTTP は偽の応答、時計は偽の時計、DB はインメモリのリポジトリに置き換える ([R12](./research.md#r12-テスト戦略))。実 DB を使うテストは `integration` マーカーに分け、既定の実行から外す。 |
| II. コミット前の品質ゲート | ✅ 適合 | mypy (strict)、ruff check、ruff format の設定を `pyproject.toml` に置く。型ヒントを同梱したライブラリ (psycopg 3, rich) を選ぶ。BeautifulSoup の型スタブには `types-beautifulsoup4` を使わず、bs4 同梱の型を使う。requests 用に `types-requests` を開発依存に加える。 |
| III. 言語規約 | ✅ 適合 | コード中のコメントと docstring は英語、ドキュメントは日本語で書く。CLI の利用者向けメッセージ (サマリやエラー) は日本語にする。 |
| Tooling Standards | ⚠️ 要修正 | 現状の `pyproject.toml` では `ruff` が実行時の依存に入っている。開発依存 (`[dependency-groups] dev`) に移すことをタスクに含める。 |
| Development Workflow | ✅ 適合 | tasks.md にテストタスクと、`ruff format` → `ruff check` → `mypy` → `pytest` の品質ゲートを含める。 |

**Post-Design Re-check (Phase 1 後)**: data-model と CLI 契約を確定した後で再評価したが、新たな違反はない。DB とのやり取りは `CardRepository` プロトコルで抽象化し、取り込み処理 (`sync`) をインメモリ実装で単体テストできる設計にした。これで原則 I を満たす。

## Project Structure

### Documentation (this feature)

```text
specs/001-fetch-card-data/
├── plan.md              # This file
├── research.md          # Phase 0: 技術調査と判断
├── data-model.md        # Phase 1: テーブル定義と内部モデル
├── quickstart.md        # Phase 1: 端から端までの検証手順
├── contracts/
│   └── cli.md           # Phase 1: `ocg-card-db fetch` の契約
├── checklists/
│   └── requirements.md  # 仕様の品質チェックリスト
└── tasks.md             # Phase 2 (/speckit-tasks で作成)
```

### Source Code (repository root)

```text
compose.yaml                     # PostgreSQL 17 + 名前付きボリューム pgdata
.env.example                     # POSTGRES_* と DATABASE_URL の例
pyproject.toml                   # 依存, scripts, ruff/mypy/pytest の設定

src/ocg_card_db/
├── __init__.py                  # main() → cli.main()
├── cli.py                       # argparse, 終了コード, DB 接続の事前確認
├── models.py                    # ParsedCard / ParsedMonster / ParsedPage / SyncResult
├── masters.py                   # 区分マスタの名称 → ID の対応表 (公式フォームの値)
├── parser.py                    # 一覧 HTML → ParsedPage (純粋関数), CardParseError
├── client.py                    # OfficialDbClient: セッション確立, ページ取得, 再試行, セッション回復
├── rate_limit.py                # RateLimiter (時計と sleep を注入できる)
├── repository.py                # CardRepository プロトコル + PostgresCardRepository
├── schema.sql                   # CREATE TABLE IF NOT EXISTS + マスタの投入 (パッケージに同梱)
├── sync.py                      # 取り込み処理: ページループ, 停止判定, 件数の集計
└── progress.py                  # rich による進捗表示と、端末でない場合の行ログ

tests/
├── conftest.py
├── fixtures/                    # 公式DBの一覧 HTML の抜粋 (カード種別ごと, 該当なし, セッション切れ)
├── unit/
│   ├── test_parser.py
│   ├── test_rate_limit.py
│   ├── test_client.py           # 偽の HTTP 応答で再試行とセッション回復を確かめる
│   ├── test_sync.py             # 偽のクライアント + インメモリのリポジトリ
│   ├── test_masters.py
│   └── test_cli.py
└── integration/
    └── test_postgres_repository.py   # @pytest.mark.integration, 専用の <dbname>_test DB を使う
```

**Structure Decision**: 既存の `src/ocg_card_db` パッケージ (uv_build、src レイアウト) に、上記の単一プロジェクト構成で実装する。試作のモジュール (`fetch.py` / `parse.py` / `load.py`) は持ち込まない。抽出規則とマスタ値だけを `parser.py` / `masters.py` / `schema.sql` に移す。部品の依存の向きは `cli → sync → (client, parser, repository, progress)` とし、`sync` は具象クラスではなくプロトコルに依存させてテストしやすくする。

## Design Notes

- **取り込みのループ** (`sync.run`): `client.fetch_page(n)` → `parser.parse_page` → `repository.existing_cids(cids)` → `repository.upsert_page(cards)` (1トランザクション) → 停止判定、の順に処理する。全体件数は1ページ目から取得し、`ceil(total / 100)` を全ページ数とする。カード行が0件のページが来たら `completed` とする。
- **停止判定**: [R5](./research.md#r5-差分取り込みの停止判定) に従い、ページ単位で判定する。
- **更新の検出**: [R9](./research.md#r9-冪等な格納と更新の検出) に従い、`content_hash` を比べる。
- **中断**: `KeyboardInterrupt` を受けたら、処理中のページをロールバックしてサマリを出し、終了コード130で終わる。
- **DB の事前確認**: `cli` が最初に接続してスキーマを適用し、失敗したら終了コード3で終わる。公式DBへのリクエストはその後に送る。
- **ログ**: 進捗は標準エラー出力、サマリは標準出力に出す ([contracts/cli.md](./contracts/cli.md))。

## Complexity Tracking

憲章の違反はない (Tooling Standards の ruff の依存の位置は、修正タスクとして対応する)。
