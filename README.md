# ocg-card-db

遊戯王OCG公式カードデータベースのカード情報を取得し、PostgreSQL に正規化して格納するツールです。
AI エージェントによるカード検索の土台となるデータベースを構築・最新化します。

## 必要なもの

- Docker / docker compose
- [uv](https://docs.astral.sh/uv/)

## セットアップ

```sh
uv sync
cp .env.example .env          # 必要に応じて接続情報を変更
docker compose up -d --wait   # PostgreSQL を起動 (データは名前付きボリューム pgdata に永続化)
```

## カードの取り込み

```sh
# 通常モード: 新しい順に取得し、既存カードを含むページに到達したら停止 (差分の最新化)
uv run ocg-card-db fetch

# 全件モード: 重複で停止せず全ページを走査し、変更のあったカードを上書き
uv run ocg-card-db fetch --full

# 動作確認用: 先頭 1 ページ (100 件) だけ取得
uv run ocg-card-db fetch --max-pages 1
```

- 接続情報は環境変数 `DATABASE_URL` から読みます。カレントディレクトリ (または親ディレクトリ) に `.env` があれば
  自動で読み込みます (既に設定済みの環境変数が優先)。どちらにもない場合は `--database-url` で指定してください。
- 公式DBへのリクエストは既定で 3 秒以上の間隔をあけます (`--interval` で変更可、下限 1 秒)。
- 取得中は進捗バー (ページ数・件数・割合・残り時間の目安) を表示し、終了時にサマリを出力します。
- オプションと終了コードの詳細は [CLI 契約](specs/001-fetch-card-data/contracts/cli.md) を参照してください。

> **初回の取り込みが途中で中断した場合**は、`--full` で再実行してください。
> 通常モードは最新側の既存カードに到達した時点で停止するため、未取得の古いカードを補完できません。
> エラッタ (テキスト修正) の反映も `--full` で行います。

## カードを探す (シナジー探し)

取り込んだカードを、テキストの正規表現とプロパティで探せます。Claude Code のスキル `synergy`
(`.claude/skills/synergy/`) がこれらのコマンドを使って、デッキに相性の良いカードを根拠つきで探します。

```sh
# 光属性・ランク7のエクシーズモンスター
uv run ocg-card-db cards search --type monster --attribute 光 --monster-type エクシーズ --rank 7
# カードのプロパティとテキストを効果ごとに表示
uv run ocg-card-db cards show 死者蘇生
# デッキレシピの中身
uv run ocg-card-db cards deck evals/synergy/decks/elfnote.yaml

# 公式DBの人気デッキランキングと公開デッキを取り込み、カードに採用例を示す (一定間隔でアクセスする)
uv run ocg-card-db decks fetch
uv run ocg-card-db cards trends
uv run ocg-card-db cards cooccur 'レイズ・ムーンの帳 シエロ'
```

- コマンドの詳細は [CLI 契約](specs/003-synergy-text-search/contracts/cli.md) と
  [道具の使い方](.claude/skills/synergy/reference.md) を参照してください。
- 方針は [シナジー探しの戦略](docs/strategy/synergy-agent.md)、質の測り方は
  [quickstart](specs/003-synergy-text-search/quickstart.md) の 6 にあります。

## ローカルDBの操作

```sh
docker compose down             # 停止 (データは残る)
docker compose up -d --wait     # 再起動
docker compose down -v          # 停止してデータも削除

docker compose exec db psql -U ocg -d ocg_card_db -c "select count(*) from cards"
```

テーブル構成は [データモデル](specs/001-fetch-card-data/data-model.md) を参照してください。
区分マスタの ID は公式DBの検索フォームの値と同じです。

## 開発

結合テストは専用のテスト用DBで実行し、カードを格納した DB には触れません。
`TEST_DATABASE_URL` があればそれを使い、なければ `DATABASE_URL` の DB 名に `_test` を付けた DB
(例: `ocg_card_db_test`) を同じサーバに自動作成して使います。

コミット前に次の品質ゲートをすべて通してください。

```sh
uv run ruff format
uv run ruff check
uv run mypy
uv run pytest                                  # 単体テスト (ネットワーク・DB 不要)
uv run pytest -m integration                  # 結合テスト (起動中の PostgreSQL が必要)
```
