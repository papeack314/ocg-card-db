# Implementation Plan: テキスト検索とカードのプロパティによるシナジー探し

**Branch**: `003-synergy-text-search` | **Date**: 2026-12-01 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/003-synergy-text-search/spec.md`

## Summary

ローカルDB (001) のカードを、テキストの正規表現とプロパティで探し、公開デッキの採用例を添えて示す CLI の道具と、
それを使ってシナジーを探す Claude Code のスキル、その質を測る手順を作る。道具・スキル・測定の手順は
ブランチ上で作成済み (FR-001〜FR-041) であり、本計画は残りの作業を扱う。

- **FR-050**: 検索の件数の不足はコード上再現しない (research R1)。表示件数を単体テストで固定し、道具の使い方に
  件数が減って見える理由を書く。
- **FR-051**: 環境変数 `OCG_HIDE_ADOPTION` で指定したカードを、全ての `cards` コマンドの採用例から黙って除く (R2)。
- **FR-052**: `cards cooccur` で、指定したカードと同じ公開デッキに入っているカードをデッキ数とともに示す (R3)。
- **FR-053**: カード名をルール上別の名前として扱うカードに、表示で印を付ける。名前の検索には含めない (R4)。
- **FR-054〜FR-056**: 型 C のシナリオの追加 (運用者の提供待ち)、M6 の測り直し、方針文書の確定 (R5〜R7)。

## Technical Context

**Language/Version**: Python 3.14

**Primary Dependencies**: psycopg (ローカルDB)、python-dotenv、requests (公開デッキの取得)、
PyYAML (レシピ)。001 の `RateLimiter` を再利用する。新しい依存は加えない。ただし PyYAML は `cards deck` が実行時に
使うのに開発用の依存 (`dependency-groups.dev`) にしかないので、実行時の依存 (`project.dependencies`) へ移す
(2026-12-01 に発見)。

**Storage**: PostgreSQL (001 と同じ)。公開デッキの 3 テーブルは作成済み。残りの作業でスキーマは変えない。

**Testing**: pytest (単体テストは DB・ネットワークに依存しない。DB からの読み込みと計算を分け、計算を純粋な
関数として試す)

**Target Platform**: 運用者の手元の Linux (WSL2)。Claude Code のスキルから CLI を呼ぶ。

**Project Type**: CLI ツール (単一プロジェクト)

**Performance Goals**: 1回の呼び出しが全カード (約14,400枚) を対象に数秒以内 (SC-002)。計測では 0.6 秒前後。

**Constraints**: 公式DBへのリクエストは下限つきの間隔をあける。採用例を順位付けに使わない (FR-016)。
測定で隠したカードを出力から推測できないようにする (FR-051)。

**Scale/Scope**: カード約 1.4 万枚、公開デッキ百件規模、シナリオ 6 問 (+型 C)。

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| 原則 | 状態 | 内容 |
|---|---|---|
| I. pytest による単体テスト | ✅ | 作成済みの部分は `tests/unit/test_search.py`・`test_public_decks.py`・`test_decks.py` がある。追加の FR-050〜FR-053 は、それぞれ単体テストを伴う (件数の固定、隠す処理、共起の集計、ルール上の名前の読み取り)。DB を使う部分は読み込みだけにし、計算を純粋な関数で試す |
| II. コミット前の品質ゲート | ✅ | `ruff format`・`ruff check`・`mypy`・`pytest` を各コミットの前に実行する (2026-12-01 時点で全て成功)。tasks.md に品質ゲートのタスクを置く |
| III. 言語規約 | ✅ | コードのコメント・docstring は英語、仕様・計画・スキルの文書・測定の記録は日本語 |
| Tooling Standards | ⚠️→✅ | 道具の設定は `pyproject.toml` のまま。新しいツールは加えない。PyYAML が実行時に要るのに開発用の依存にしかない点を、`project.dependencies` へ移して直す (tasks に入れる) |

**Phase 1 後の再確認**: 設計 (contracts/cli.md、data-model.md) は上の表を変えない。共起の集計を SQL ではなく
Python で行うのは、原則 I (単体テストが外部サービスに依存しない) を満たすため。違反はない。

## Project Structure

### Documentation (this feature)

```text
specs/003-synergy-text-search/
├── spec.md
├── plan.md              # 本ファイル
├── research.md          # 残りの作業の決定と、作成済みの部分の決定の記録
├── data-model.md        # 公開デッキのテーブルと、メモリ上の値
├── quickstart.md        # 確かめる手順と測定の手順
├── contracts/cli.md     # cards / decks のコマンドの契約
├── checklists/requirements.md
└── tasks.md             # /speckit-tasks で作る
```

### Source Code (repository root)

```text
src/ocg_card_db/
├── cli.py               # cards / decks のサブコマンド (cooccur と OCG_HIDE_ADOPTION の読み込みを追加)
├── search.py            # 検索・表示・レシピ・ランキング (ルール上の名前の読み取りと印を追加)
├── public_decks.py      # 公開デッキの取得・保存・採用例 (隠す処理と共起の集計を追加)
└── decks.py             # デッキレシピの読み込み

tests/unit/
├── test_search.py       # 件数の固定、ルール上の名前
├── test_public_decks.py # 隠す処理、共起
└── test_decks.py

.claude/skills/synergy/
├── SKILL.md             # 手順 (共起とルール上の名前の使い方を追加)
├── reference.md         # 道具の使い方 (contracts/cli.md と一致させる)
└── lenses.md            # 分析の観点

evals/synergy/
├── scenarios.yaml       # 型 C のシナリオを追加 (運用者の提供)
├── decks/               # レシピ
└── runs/                # 測定の記録 (M6 を追加)

docs/strategy/synergy-agent.md   # 確定させる (FR-056)
```

**Structure Decision**: 001 と同じ単一プロジェクト。新しいモジュールは作らず、既存の `search.py`・
`public_decks.py`・`cli.py` に加える。

## Complexity Tracking

憲章の違反はないため、記載なし。
