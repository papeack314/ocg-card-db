# Data Model: テキスト検索とカードのプロパティによるシナジー探し

**Feature**: [spec.md](spec.md) | **Date**: 2026-12-01

001 のカードのテーブル (`cards` とその子テーブル) は読むだけで変えない。本機能が足すのは、公開デッキの
3 つのテーブル (作成済み) と、メモリ上の値 (検索の条件・採用例・共起・ルール上の名前) である。

## 永続化するもの (作成済み、`src/ocg_card_db/public_decks.py` の `SCHEMA`)

### deck_trends — 人気デッキランキング

| 列 | 型 | 説明 |
|---|---|---|
| `fetched_on` | date | 取り込んだ日。主キーの一部 |
| `rank` | smallint | 順位。主キーの一部 |
| `label` | text | テーマ名、または組み合わせ (「A + B」) |
| `category_ids` | integer[] | 公式DBのテーマの番号 |
| `card_cids` | integer[] | 主な採用カード |

- 同じ日に取り込み直すと、その日の同じ順位を上書きする。表示には最新の `fetched_on` を使う (FR-012)。

### public_decks — 公開デッキ

| 列 | 型 | 説明 |
|---|---|---|
| `cgid`, `dno` | text, integer | 作成者とデッキ番号。主キー |
| `name` | text | デッキ名 |
| `category_label` | text | 取り込んだときのランキングのテーマ名 (採用例の「テーマごと」の単位) |
| `category_ids` | integer[] | そのテーマの番号 |
| `categories` | text[] | デッキに登録されたテーマ |
| `likes` | integer, null | いいね数 (ログイン時のみ表示されるので通常は null) |
| `fetched_at` | timestamptz | 取り込んだ時刻 |

- 取り込み直すと、同じ (`cgid`, `dno`) の行を消してから入れ直す (子の行も消える)。

### public_deck_cards — 公開デッキのカード

| 列 | 型 | 説明 |
|---|---|---|
| `cgid`, `dno` | text, integer | 公開デッキ (外部キー、削除は連鎖) |
| `section` | text | `main` / `extra` / `side` |
| `cid` | integer | カード (ローカルDBにないカードもあり得るので `cards` への外部キーは張らない) |
| `count` | smallint | 枚数 |

## メモリ上の値

### Card (作成済み、`search.Card`)

名前・読み・プロパティ (属性・種族・種類・レベル/ランク/リンク・攻守・Pスケール・リンクマーカー)・テキスト・
ペンデュラム効果。検索のたびにローカルDBから全件読み込む。

### CardFilter (作成済み、`search.CardFilter`)

検索の条件。FR-001〜FR-003 の各条件と組み合わせの規則 (and / or) を持つ。範囲は `Range` (`5`、`5-8`、`7-`、`-4`)。

### Effect (作成済み、`search.split_effects` の結果)

テキストを効果 (①②…) ごとに分けたもの。`timing_miss` (任意の「時」の誘発効果か) を持つ (FR-006)。

### Adoption (作成済み、`public_decks.Adoption`)

カードごとの採用例。メイン・EX・サイドに入っているデッキ数と、テーマごとのデッキ数の一覧。
`public_deck_cards` に現れないカードは採用例なし。

- **隠す (FR-051、追加)**: `OCG_HIDE_ADOPTION` で指定したカードは、Adoption の対応から取り除き、
  ランキングの主な採用カードと共起の集計からも取り除く。取り除いたカードは、出力の上では「採用例なし」と
  区別できない。

### Cooccurrence (追加、FR-052)

| 項目 | 説明 |
|---|---|
| 対象のカード | 指定したカード |
| 対象を含むデッキ数 N | 区分 (`main` / `extra` / `side`、省略時は全て) で対象を含む公開デッキの数 |
| 各カードのデッキ数 n | 対象を含むデッキのうち、そのカードも (区分を問わず) 含むデッキの数 |
| テーマごとのデッキ数 | n の内訳を `category_label` ごとに |

- 対象のカード自身と、隠したカードは結果に含めない。
- 並びは n の多い順、同数は新しい順 (公式DBの登録順)。

### RuleName (追加、FR-053)

| 項目 | 説明 |
|---|---|
| names | ルール上の名前の一覧 (「X」、複数あり得る) |
| also | `True`: 「としても扱う」(X のカードにも含まれる) / `False`: 「として扱う」(名前が X になる) |

- テキストから読み取る (research.md R4 の形)。読み取れないカードは RuleName を持たない。
- 名前の条件 (`--name`) の照合には使わない。

## シナリオと測定の記録 (作成済み、ファイル)

- **シナリオ** (`evals/synergy/scenarios.yaml`): `id`、`type` (A〜D)、`deck`、`held_out`、`question`、
  `expect` (card と points)、`also_accepted`、`borderline`、`rejected` (cards と reason)。FR-040。
- **デッキレシピ** (`evals/synergy/decks/*.yaml`): `name`、`main` / `extra` / `side` (name・cid・count)。
- **測定の記録** (`evals/synergy/runs/<日付>[-mN].md`): 条件、問いごとの結果の表、分かったこと、道具の不足。FR-041。
