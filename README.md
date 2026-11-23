# ocg-card-db

遊戯王OCGカードDB(公式カードデータベース)の検索DBを作る試作。

## 手順

```sh
# 1. 公式サイトから一覧HTMLを取得(100件/ページ) -> data/raw/
uv run python -m ocg_card_db.fetch --pages 5

# 2. HTMLをパース -> data/cards.jsonl
uv run python -m ocg_card_db.parse

# 3. Postgres を起動(データは名前付きボリューム pgdata に永続化)
cp .env.example .env
docker compose up -d --wait

# 4. 取り込み(upsert なので再実行しても重複しない)
uv run python -m ocg_card_db.load

# 接続確認
docker compose exec db psql -U ocg -d ocg_card_db -c "select count(*) from cards"
```

`docker compose down` ではデータは残ります。消す場合は `docker compose down -v` です。
