# Implementation Plan: カード効果の構造化表現 (Effect IR)

**Branch**: `002-effect-ir` | **Date**: 2026-11-23 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/002-effect-ir/spec.md`

## Summary

001 で格納したカードテキストを、効果ごとの構造化表現 (効果表現) に変換して PostgreSQL に格納し、
役割検索と資源照合を CLI と Python API で提供する。

- **型**: 効果表現を Pydantic v2 で定義し、同じ定義から JSON Schema を書き出す ([R1](./research.md#r1-効果表現の型定義))。
- **前処理**: 効果の分割、回数制限、素材の行、召喚条件、別名・テーマ扱い、「」内の参照を、規則で文字位置付きで取り出す ([R3](./research.md#r3-規則に基づく前処理))。
- **抽出**: `claude -p --output-format json --json-schema ... --tools "" --safe-mode` を子プロセスで呼び、5枚ずつ構造化させる。
  利用枠の上限では停止し、再実行で再開する ([R2](./research.md#r2-言語モデルの呼び出し方法-claude--p))。
- **検証**: スキーマ、前処理との整合、参照の解決、元テキストの被覆率で判定し、問題があれば要レビューにする ([R9](./research.md#r9-自動検証と要レビューの判定))。
- **格納**: 正本を JSONB で、検索用に正規化した表へ展開する。`content_hash` でテキストの変更を検知する ([R5](./research.md#r5-格納方式))。
- **検索・照合**: 効果表現をメモリ上に索引し、イベントの親子関係と述語木の包含・交差で照合する ([R6](./research.md#r6-検索照合の実行方式)、[R8](./research.md#r8-フィルター-述語木-の包含と交差))。
- **評価**: リポジトリの正解データ (文章を含めない) と評価ケースで、一致率と合否を出す ([R11](./research.md#r11-正解データと評価))。

パイロット集合は、定義どおりに解決すると約380枚になる (仕様の「約1,000枚」は概数。[R14](./research.md#r14-パイロット集合の実際の規模-要報告))。

## Technical Context

**Language/Version**: Python 3.14 (uv で管理)

**Primary Dependencies**: 既存の psycopg 3、rich、python-dotenv に加え、**pydantic v2** (効果表現の型と検証) を実行時の依存に追加する。
pyyaml (パイロット集合と評価ケースの読み込み) は現在開発依存にあるため、実行時の依存へ移す。
言語モデルは、利用者の環境にインストールされた Claude Code (`claude` コマンド) を子プロセスとして呼ぶ (Python の依存関係ではない)。

**Storage**: PostgreSQL 17 (001 と同じ DB)。新しい表は `src/ocg_card_db/ir/schema.sql` に置く。

**Testing**: pytest。単体テストは DB と `claude` に依存しない (偽のリポジトリ・偽の抽出器・偽のコマンド実行)。
実 DB を使うテストは `integration` マーカー。実際の `claude -p` 呼び出しは quickstart で手動確認する。

**Target Platform**: 開発者のローカル環境 (Linux / WSL2 / macOS)。Docker と Claude Code (ログイン済み) が使えること。

**Project Type**: CLI と Python ライブラリ (単一パッケージ `ocg_card_db` に `ir` サブパッケージを追加)

**Performance Goals**: 検索・照合はパイロット集合で5秒以内 (SC-006)。全件抽出は約75回の呼び出しで、中断を含めて暦日3日以内 (SC-008)。

**Constraints**: カードテキストの文章をリポジトリに入れない (正解データは文字位置のみ)。`claude -p` へ送るのはカードテキストと指示のみ。
利用枠の上限で停止したら、結果を失わずに再開できること。

**Scale/Scope**: パイロット集合 約380枚、効果 約700件。全カード (約1.4万枚) に広げても、検索・照合はメモリ上で処理できる規模。

未解決の NEEDS CLARIFICATION はない。

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| 原則 | 判定 | 根拠 |
|------|------|------|
| I. pytest による単体テスト | ✅ 適合 | 前処理・述語木の判定・イベントの包含・検証・評価の一致判定・照合を純粋関数として単体テストする。`claude -p` は `Extractor` プロトコルとコマンド実行関数の差し替えで隔離し、DB はインメモリのリポジトリで置き換える ([R13](./research.md#r13-テスト戦略-憲章-i))。 |
| II. コミット前の品質ゲート | ✅ 適合 | Pydantic v2 は型情報を同梱しており、mypy strict で使える (mypy の pydantic プラグインを `pyproject.toml` に設定する)。pyyaml を実行時依存に移すのに合わせ、`types-pyyaml` は開発依存に残す。 |
| III. 言語規約 | ✅ 適合 | コードのコメント・docstring は英語、ドキュメントと CLI のメッセージは日本語。語彙 (enum) の識別子は英語で、表示名を日本語で持つ。抽出の指示 (プロンプト) は日本語のカードテキストを扱うため、指示文は英語、語彙の説明に日本語の用例を併記する。 |
| Tooling Standards | ✅ 適合 | 依存関係とツールの設定は `pyproject.toml` に置き、`uv run` で実行する。 |
| Development Workflow | ✅ 適合 | tasks.md の各実装タスクにテストを含め、`ruff format` → `ruff check` → `mypy` → `pytest` の品質ゲートを置く。 |

**Post-Design Re-check (Phase 1 後)**: data-model・CLI 契約・クエリ契約を確定した後で再評価したが、新たな違反はない。
外部プロセス (`claude`) と DB をどちらもプロトコルで抽象化したため、抽出の流れ全体 (前処理 → 抽出 → 検証 → 格納) を
インメモリで単体テストできる。

## Project Structure

### Documentation (this feature)

```text
specs/002-effect-ir/
├── plan.md              # This file
├── research.md          # Phase 0: 技術調査と判断
├── data-model.md        # Phase 1: 効果表現の形と DB の表
├── quickstart.md        # Phase 1: 端から端までの検証手順
├── contracts/
│   ├── cli.md           # Phase 1: `ocg-card-db ir ...` の契約
│   └── query-api.md     # Phase 1: 検索・照合の Python API とクエリ形式
├── checklists/
│   └── requirements.md  # 仕様の品質チェックリスト
└── tasks.md             # Phase 2 (/speckit-tasks で作成)
```

### Source Code (repository root)

```text
src/ocg_card_db/
├── cli.py                    # 既存。`ir` サブコマンド群を登録する
└── ir/
    ├── __init__.py
    ├── model.py              # 効果表現の Pydantic モデル (CardEffectIR, Effect, Action, Filter, ...)
    ├── vocab.py              # Zone, Verb, EventType とイベントの親子関係
    ├── preprocess.py         # 規則に基づく前処理 (文字位置付きの断片)
    ├── prompts/
    │   └── extract.md        # 抽出の指示のテンプレート (英語の指示 + 語彙の説明)
    ├── extractor.py          # Extractor プロトコルと ClaudeCliExtractor (`claude -p` の呼び出しと結果の解釈)
    ├── validate.py           # 自動検証と要レビューの判定
    ├── repository.py         # IRRepository プロトコル、PostgreSQL 実装、展開した表への書き込み
    ├── schema.sql            # card_effect_irs と ir_* の表 (冪等な DDL)
    ├── pilot.py              # パイロット集合の定義の読み込みと解決
    ├── pipeline.py           # 抽出の流れ (対象の決定 → 前処理 → 抽出 → 検証 → 格納、停止と再開)
    ├── filters.py            # 述語木の正規化、包含・交差の判定
    ├── query.py              # IRIndex: 役割検索と資源照合 (公開 API)
    ├── review.py             # レビューの書き出しと読み込み
    ├── evaluate.py           # 正解データとの比較、評価ケースの実行
    └── cli.py                # `ir` サブコマンドの引数解析と表示

pilot/
└── pilot_set.yaml            # パイロット集合の定義 (汎用カード約200枚は実装時に AI 案を運用者が確定)

evals/effect_ir/
├── gold/                     # 正解データ <cid>.json (カードテキストの文章は含めない)
└── cases.yaml                # 評価ケース (SC-005)

tests/
├── unit/ir/                  # 上記モジュールごとの単体テスト (架空の短い例文を使う)
└── integration/ir/           # 実 DB での格納・展開・照合 (integration マーカー)
```

**Structure Decision**: 001 の単一パッケージ構成を維持し、効果表現に関する部品を `ocg_card_db.ir` サブパッケージにまとめる。
001 の取得処理 (`sync` など) には手を入れず、`cards.content_hash` を読むだけにする。

## 進め方 (tasks.md へ渡す順序の目安)

1. 語彙とモデル (vocab, model) → JSON Schema の書き出し
2. 前処理 (preprocess) — 規則だけで効果数・回数制限・素材の行を取り出し、DB 全件で動作を確認する
3. DB の表とリポジトリ (schema.sql, repository)
4. 抽出器と流れ (extractor, validate, pipeline) — 偽の抽出器で単体テスト、少数のカードで実際に `claude -p` を確認
5. パイロット集合の定義 (pilot) — 汎用カード約200枚の候補を AI が作り、運用者が確定する
6. 全件抽出 → 要レビューの傾向を確認 → 指示の改善
7. レビューと正解データ (review) — 正解データ約200枚を作成する (人の作業。最大の工数)
8. 評価 (evaluate) と評価ケース (cases.yaml)
9. 述語木の判定と検索・照合 (filters, query) → 評価ケースの合格

## Complexity Tracking

憲章への違反はないため、記載なし。
