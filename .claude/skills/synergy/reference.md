# 道具の使い方 (シナジー探しのスキル)

リポジトリのルートで `uv run ocg-card-db cards ...` として呼ぶ。接続情報は `.env` から読む。1回の呼び出しは
1秒前後。対象はローカルDBの全カード (約14,400枚)。結果は新しい順 (公式DBの登録順)。

## カードを読む

- `cards show 名前 [名前 ...]`: プロパティ (属性・種族・種類・レベル/ランク/リンク・攻守・Pスケール・
  リンクマーカー) とテキスト全文を、効果 (①②…) ごとに示す。任意の「〜時に発動できる」誘発効果には
  「タイミングを逃し得る」と付ける (誘発即時効果、強制の効果、「〜場合」の効果、フェイズの開始時・終了時や
  ダメージ計算時に発動する効果には付けない)。印は文言からの機械的な判定なので、原文でも確かめる。
  名前が違うと、名前を含むカードを候補として示す。名前に空白を含むときは引用符で囲む。
- `cards deck レシピ`: デッキレシピ (`evals/synergy/decks/*.yaml`、または保存した HTML) のカードと枚数、
  各カードのプロパティ。

## 探す: `cards search`

```text
cards search [正規表現] [--text 正規表現 ...] [--not-text 正規表現 ...] [--name 正規表現 ...] [--not-name 正規表現 ...]
             [--type モンスター|魔法|罠] [--spell-trap-type 通常|速攻|永続|装備|フィールド|儀式|カウンター]
             [--attribute 光 ...] [--race 戦士 ...] [--monster-type チューナー ...] [--not-monster-type ...]
             [--level 範囲] [--rank 範囲] [--link 範囲] [--atk 範囲] [--defense 範囲] [--scale 範囲]
             [--extra-deck | --main-deck] [--timing-miss] [--full] [--limit N]
```

- 条件は全て and。同じオプションを繰り返したとき、`--text` / `--not-text` / `--name` / `--not-name` / `--monster-type` は
  全てを満たすもの (and)、`--type` / `--spell-trap-type` / `--attribute` / `--race` はいずれか (or)。
- 先頭の正規表現は名前・テキストのどこかに当たればよい。`--text` はテキスト (ペンデュラム効果を含む) に当たる。
  正規表現は1行 (効果の1つ) ごとではなくテキスト全体に当たる。
- 範囲は `5`、`5-8`、`7-` (7以上)、`-4` (4以下)。
- `--attribute 光` は「光属性」、`--race 戦士` は「戦士族」と同じ。`--type monster` / `spell` / `trap` も使える。
- `--monster-type` の値: 通常、効果、融合、儀式、トゥーン、スピリット、ユニオン、デュアル、チューナー、
  シンクロ、エクシーズ、リバース、ペンデュラム、特殊召喚、リンク。
- `--extra-deck` はEXデッキのモンスター (融合・シンクロ・エクシーズ・リンク) だけ、`--main-deck` はそれ以外だけ。
- `--timing-miss` はタイミングを逃し得る誘発効果を持つカードだけ。
- 出力は既定で、`--text` と先頭の正規表現に当たった行だけを示す (条件がなければ全文)。`--full` で全文。
- テキストの数字は全角 (「レベル７」「１枚」)。「レベル7」と半角で書くと当たらない。プロパティの絞り込み
  (`--level 7`) を使うほうが確実。

## 例

```bash
# 光属性・ランク7のXモンスター
uv run ocg-card-db cards search --type monster --attribute 光 --monster-type エクシーズ --rank 7
# リリースされた場合に誘発するレベル8の儀式モンスター
uv run ocg-card-db cards search --text 'リリースされた場合' --monster-type 儀式 --level 8
# アンデット族のチューナー (手札誘発を含む)
uv run ocg-card-db cards search --race アンデット --monster-type チューナー
# デッキから墓地へ送る効果を含む速攻魔法
uv run ocg-card-db cards search --type 魔法 --spell-trap-type 速攻 --text 'デッキから[^。]*墓地へ送'
# 「X」の名前が記されたカード (カード名を「」で書く)
uv run ocg-card-db cards search --text '「ハーピィ・レディ」'
```
