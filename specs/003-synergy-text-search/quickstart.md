# Quickstart: テキスト検索とカードのプロパティによるシナジー探し

**Feature**: [spec.md](spec.md) | **Date**: 2026-12-01

機能が動くことを確かめる手順。コマンドの書式と出力は [contracts/cli.md](contracts/cli.md) を参照。

## 前提

- 001 の手順でローカルDBが起動し、カードが取り込まれている (`docker compose up -d`、`uv run ocg-card-db fetch`)。
- `.env` に `DATABASE_URL` がある。
- 作業はリポジトリのルートで行う。

## 1. 品質ゲート (憲章 II)

```bash
uv run ruff format --check src tests
uv run ruff check src tests
uv run mypy
uv run pytest
```

期待: 全て成功する。単体テストはローカルDBにも公式DBにも接続しない。

## 2. カードを探して読む (User Story 1)

```bash
uv run ocg-card-db cards search --type monster --attribute 光 --monster-type エクシーズ --rank 7
uv run ocg-card-db cards search --race 戦士 --limit 5      # 表示件数が 5 (総件数が 5 以上のとき)
uv run ocg-card-db cards show 'ハーピィ・レディ 三姉妹'   # 空白の違いを無視して《ハーピィ・レディ三姉妹》
uv run ocg-card-db cards search --name エルフェンノーツ        # 読みにだけテーマ名があるカードも当たる
uv run ocg-card-db cards search --text 'ルール上「'  --limit 5  # ルール上の名前の印が付く (FR-053)
uv run ocg-card-db cards search --text '('                      # 正規表現の誤り → エラー、終了コード 2
```

期待: 各カードが条件を全て満たす。「〜時に発動できる」任意の誘発効果に「タイミングを逃し得る」の印が付く。

## 3. 採用例 (User Story 2)

```bash
uv run ocg-card-db decks fetch --top 30 --per-category 5   # 公式DBに一定間隔でアクセスする (数十分)
uv run ocg-card-db cards trends
uv run ocg-card-db cards search --adopted-in レイズ --not-name レイズ
uv run ocg-card-db cards cooccur 'レイズ・ムーンの帳 シエロ' --limit 10   # 共起 (FR-052)
```

期待: 取り込んだ件数が表示される。カードに `[採用例: …]` か `[採用例なし]` が付き、テーマは省略されない。
共起は「<n>/<N>」で示され、見出しに「採用率ではない」とある。

## 4. デッキレシピ (User Story 3)

```bash
uv run ocg-card-db cards deck evals/synergy/decks/elfnote.yaml
```

期待: メイン・EX・サイドごとのカードと枚数がレシピどおりに示される。

## 5. 採用例を隠す (FR-051)

```bash
OCG_HIDE_ADOPTION='死者蘇生、マジックカード「死者蘇生」' uv run ocg-card-db cards show 死者蘇生
OCG_HIDE_ADOPTION='死者蘇生' uv run ocg-card-db cards search --adopted --name '^死者蘇生$'
OCG_HIDE_ADOPTION='死者蘇生' uv run ocg-card-db cards trends | grep -c 死者蘇生
```

期待: 1 つ目は `[採用例なし]`、2 つ目は 0 件、3 つ目は 0。隠したことは出力に出ない。

## 6. 測定 (User Story 5、M6)

1. `evals/synergy/scenarios.yaml` の問いごとに、`held_out` を除いたレシピを作り、デッキ名を伏せて
   `q-<問いの番号>.yaml` として作業用のディレクトリ (`tmp/`) に置く。
2. 全問の `held_out` を `.env` の `OCG_HIDE_ADOPTION` に書く (問いごとに変える場合は、その問いの分だけ)。
3. 答えを知らないサブエージェントを問いごとに1体起動し、スキル `synergy` に問い文と `q-*.yaml` を渡す。
4. 答えを運用者の判定 (`expect` / `also_accepted` / `borderline` / `rejected`) と照らし、
   `evals/synergy/runs/<日付>-m6.md` に、条件・問いごとの結果・前回 (M5) との比較・分かったこと・道具の不足を書く。
5. 測定が終わったら `.env` から `OCG_HIDE_ADOPTION` を消す。

期待: 記録が M5 と同じ項目で残る。結果の良し悪しは受け入れ条件にしない。
