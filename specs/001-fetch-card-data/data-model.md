# Data Model: 公式カードデータの取得と正規化格納

**Feature**: [spec.md](./spec.md) | **Research**: [research.md](./research.md) | **Date**: 2026-11-23

この文書は、ローカルDB (PostgreSQL) の論理モデルと、アプリケーション内部で扱う解析結果のモデルを定義する。
区分マスタの ID は、公式DBの検索フォームで使われる値と同じにしている ([R6](./research.md#r6-区分マスタの-id))。

## ER 概要

```text
card_types ─┐
            │ 1
            ▼ *
spell_trap_effects ─0..1→ cards ←1── monsters ──*→ attributes
                           │ 1          │      └──*→ species
                           │            │
                           │ *          │ *
              card_monster_types   card_link_markers
                           │ *          │ *
                           ▼ 1          ▼ 1
                    monster_types   link_directions
```

- `cards` 1 : 0..1 `monsters` (モンスターカードのみ)
- `cards` * : 0..1 `spell_trap_effects` (魔法・罠カードのみ)
- `cards` * : * `monster_types` (`card_monster_types` を介する)
- `cards` * : * `link_directions` (`card_link_markers` を介する。リンクモンスターのみ)

---

## 区分マスタ

いずれも `id smallint PRIMARY KEY` と `name text NOT NULL UNIQUE` の2列を持つ。スキーマ適用時に固定値を投入する。

| テーブル | 公式パラメータ | 値 (id: name) |
|----------|----------------|---------------|
| `card_types` | `ctype` | 1: モンスター, 2: 魔法, 3: 罠 |
| `attributes` | `attr` | 11: 光属性, 12: 闇属性, 13: 水属性, 14: 炎属性, 15: 地属性, 16: 風属性, 17: 神属性 |
| `species` | `species` | 1: ドラゴン族, 2: アンデット族, 3: 悪魔族, 4: 炎族, 5: 海竜族, 6: 岩石族, 7: 機械族, 8: 魚族, 9: 恐竜族, 10: 昆虫族, 11: 獣族, 12: 獣戦士族, 13: 植物族, 14: 水族, 15: 戦士族, 16: 鳥獣族, 17: 天使族, 18: 魔法使い族, 19: 雷族, 20: 爬虫類族, 21: サイキック族, 22: 幻神獣族, 23: 創造神族, 26: 幻竜族, 27: サイバース族, 34: 幻想魔族 |
| `monster_types` | `other` | 0: 通常, 1: 効果, 2: 融合, 3: 儀式, 4: トゥーン, 5: スピリット, 6: ユニオン, 7: デュアル, 8: チューナー, 9: シンクロ, 10: エクシーズ, 14: リバース, 15: ペンデュラム, 16: 特殊召喚, 17: リンク |
| `spell_trap_effects` | `effe` | 20: 通常, 21: カウンター, 22: フィールド, 23: 装備, 24: 永続, 25: 速攻, 26: 儀式 |
| `link_directions` | `linkbtn` | 1: 左下, 2: 下, 3: 右下, 4: 左, 6: 右, 7: 左上, 8: 上, 9: 右上 (テンキー配置) |

**検証規則**: 一覧ページの名称がマスタにない場合は格納せず `CardParseError` とする (FR-015)。
HTML 上の表記とマスタ名の対応 (例: 属性の「闇属性」、種族の「ドラゴン族」) は、解析モジュールの定数として持つ。

---

## `cards` (カード)

全カード共通の項目。重複判定の単位。

| 列 | 型 | 制約 | 説明 |
|----|----|------|------|
| `cid` | integer | PK | 公式DBのカード識別子 |
| `name` | text | NOT NULL | カード名 |
| `ruby` | text | NULL 可 | 読み (ルビ) |
| `card_type_id` | smallint | NOT NULL, FK → `card_types` | モンスター/魔法/罠 |
| `text` | text | NULL 可 | カードテキスト (モンスター効果、魔法・罠の効果、通常モンスターのフレーバーテキスト) |
| `spell_trap_effect_id` | smallint | NULL 可, FK → `spell_trap_effects` | 魔法・罠の効果分類 |
| `content_hash` | char(64) | NOT NULL | 解析結果の正規化 JSON の SHA-256 ([R9](./research.md#r9-冪等な格納と更新の検出)) |
| `first_fetched_at` | timestamptz | NOT NULL, DEFAULT now() | 初めて格納した日時 |
| `updated_at` | timestamptz | NOT NULL, DEFAULT now() | 内容が最後に変わった日時 |

**制約**:
- `CHECK ((card_type_id = 1) = (spell_trap_effect_id IS NULL))`: モンスターは効果分類を持たず、魔法・罠は必ず持つ。

**インデックス**: `card_type_id`、`spell_trap_effect_id`、`name` (前方一致検索用に `text_pattern_ops`)。

---

## `monsters` (モンスター情報)

| 列 | 型 | 制約 | 説明 |
|----|----|------|------|
| `cid` | integer | PK, FK → `cards` ON DELETE CASCADE | |
| `attribute_id` | smallint | NOT NULL, FK → `attributes` | 属性 |
| `species_id` | smallint | NOT NULL, FK → `species` | 種族 |
| `level` | smallint | NULL 可 | レベル (エクシーズ・リンクは NULL) |
| `rank` | smallint | NULL 可 | ランク (エクシーズのみ) |
| `link` | smallint | NULL 可 | リンク数 (リンクのみ) |
| `atk` | integer | NULL 可 | 攻撃力。「?」は NULL |
| `def` | integer | NULL 可 | 守備力。「?」とリンク (守備力なし) は NULL |
| `atk_raw` | text | NULL 可 | 公式の表記そのもの (例: `?`, `3000`) |
| `def_raw` | text | NULL 可 | 公式の表記そのもの (例: `?`, `-`)。リンクは NULL |
| `pendulum_scale` | smallint | NULL 可 | ペンデュラムスケール |
| `pendulum_text` | text | NULL 可 | ペンデュラム効果テキスト |

**制約** (FR-012):
- `level`、`rank`、`link` のうち、値を持つのはちょうど1つ (`num_nonnulls(level, rank, link) = 1`)。
- `link IS NOT NULL` のときは `def IS NULL AND def_raw IS NULL`。
- `atk IS NULL` は `atk_raw` が「?」の場合に限る (`atk IS NOT NULL OR atk_raw = '?'`)。守備力も同様で、リンクを除く。

**インデックス**: `attribute_id`、`species_id`、`level`、`rank`、`link`、`atk`、`def`、`pendulum_scale`。

---

## `card_monster_types` (カード ⇔ モンスター種別)

| 列 | 型 | 制約 |
|----|----|------|
| `cid` | integer | FK → `cards` ON DELETE CASCADE |
| `monster_type_id` | smallint | FK → `monster_types` |

PK `(cid, monster_type_id)`。インデックスは `monster_type_id`。
一覧の【種族／融合／効果】のような種族以外の項目を、それぞれ1行として格納する。

## `card_link_markers` (カード ⇔ リンクマーカー)

| 列 | 型 | 制約 |
|----|----|------|
| `cid` | integer | FK → `cards` ON DELETE CASCADE |
| `direction_id` | smallint | FK → `link_directions` |

PK `(cid, direction_id)`。インデックスは `direction_id`。
**検証規則**: 行数は `monsters.link` と一致する (解析時に検証する)。

---

## アプリケーション内部モデル

解析モジュールが返す不変のデータクラス。DB の ID ではなく、マスタの名称を持つ。

```text
ParsedCard
  cid: int
  name: str
  ruby: str | None
  card_type: "モンスター" | "魔法" | "罠"
  text: str | None
  spell_trap_effect: str | None          # 魔法・罠のみ
  monster: ParsedMonster | None          # モンスターのみ

ParsedMonster
  attribute: str
  species: str
  monster_types: tuple[str, ...]         # 出現順を保持
  level: int | None; rank: int | None; link: int | None
  link_markers: tuple[str, ...]          # 出現順を保持
  atk: int | None; atk_raw: str | None
  def_: int | None; def_raw: str | None
  pendulum_scale: int | None; pendulum_text: str | None

ParsedPage
  cards: tuple[ParsedCard, ...]
  total_count: int | None                # 「N件」の表示。読み取れなければ None

SyncResult
  inserted: int; updated: int; unchanged: int; skipped_duplicates: int
  pages_fetched: int
  stop_reason: "completed" | "reached_existing" | "page_limit" | "error" | "interrupted"
  error: str | None
```

`content_hash` は `ParsedCard` をキー順で JSON にしたものから計算する (ID への変換前の値で計算するため、マスタ ID の採番に依存しない)。

## 状態遷移 (取り込み1回の流れ)

```text
[開始] → DB接続・スキーマ適用 ──失敗──→ [error: DB未起動]   ※公式DBへのリクエスト前
   │
   ▼
ページ取得 (RateLimiter 経由, 再試行・セッション回復あり) ──再試行上限──→ [error]
   │
   ▼
解析 ──CardParseError──→ [error]   (そのページはコミットしない)
   │
   ▼
1ページ = 1トランザクションで upsert → コミット
   │
   ├─ 通常モードで既存カードあり ──→ [reached_existing]
   ├─ 上限ページ数に到達 ──→ [page_limit]
   ├─ 最終ページ ──→ [completed]
   └─ 次ページへ
```

異常終了時も、それまでにコミットしたページの内容は保持される (FR-014)。
