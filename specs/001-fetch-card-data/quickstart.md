# Quickstart: 公式カードデータの取得と正規化格納

**Feature**: [spec.md](./spec.md) | **CLI**: [contracts/cli.md](./contracts/cli.md) | **Data Model**: [data-model.md](./data-model.md)

実装が仕様どおりに動くことを、端から端まで確かめる手順。

## 前提

- Docker と docker compose が使える
- `uv` が入っている (Python 3.14 はプロジェクトの設定に従って用意される)
- 公式DB (`www.db.yugioh-card.com`) にアクセスできる

## 1. セットアップ (SC-007: 10分以内)

```sh
uv sync
cp .env.example .env
docker compose up -d --wait
```

期待される結果: `docker compose ps` で `db` が `healthy` になる。

## 2. 品質ゲート (憲章 II)

```sh
uv run ruff format --check
uv run ruff check
uv run mypy
uv run pytest                       # 単体テストのみ。ネットワークも DB も使わない
uv run pytest -m integration        # 任意。DATABASE_URL のサーバ上の <dbname>_test (または TEST_DATABASE_URL) で実行
```

期待される結果: すべて成功する。

## 3. 部分取得による動作確認 (US1)

```sh
uv run ocg-card-db fetch --max-pages 1
```

期待される結果:
- 進捗バーに `1/全ページ数` と件数が表示される
- サマリは `停止理由: page_limit`、`新規: 100`
- Cookie 確立と検索開始の2つのリクエストの間に3秒以上の間隔がある (経過時間から確かめる)

```sh
docker compose exec db psql -U ocg -d ocg_card_db -c "select count(*) from cards"
```

期待される結果: `100`

## 4. 差分取り込み (US2, SC-004)

```sh
uv run ocg-card-db fetch
```

期待される結果 (手順3の直後に実行した場合): 1ページ目で既存カードに当たり、`停止理由: reached_existing`、`新規: 0`、1分以内に終わる。

1ページ目のカードを5枚消してから再実行し、消したカードだけが戻ることを確かめる:

```sh
docker compose exec db psql -U ocg -d ocg_card_db -c \
  "delete from cards where cid in (select cid from cards order by random() limit 5)"
uv run ocg-card-db fetch
```

期待される結果: `新規: 5`、`変更なし: 95`、`停止理由: reached_existing` (ページ単位で停止するため、同じページ内の欠落は取りこぼさない)

## 5. 全件取り込み (US1, SC-001)

```sh
uv run ocg-card-db fetch --full
```

期待される結果: `停止理由: completed`。進捗バーの全体件数 (公式DBの「N件」) と、`select count(*) from cards` の結果が一致する。

## 6. 公式DBと同じ検索ができること (SC-003)

例: 闇属性・レベル4・効果モンスター

```sql
select c.cid, c.name
from cards c
join monsters m using (cid)
join card_monster_types t using (cid)
where m.attribute_id = 12 and m.level = 4 and t.monster_type_id = 1
order by c.cid;
```

公式DBで同じ条件 (`attr=12`, レベル4, その他項目「効果」) で検索し、件数とカードが一致することを確かめる。
リンクマーカー、攻撃力・守備力の範囲、魔法・罠の効果分類などの条件でも同じように確かめる (計10パターン)。

## 7. 永続化 (US3, SC-008)

```sh
docker compose down
docker compose up -d --wait
docker compose exec db psql -U ocg -d ocg_card_db -c "select count(*) from cards"
```

期待される結果: 手順5と同じ件数が残っている (`docker compose down -v` でボリュームを消した場合だけデータが消える)。

## 8. 異常系

| 操作 | 期待される結果 |
|------|----------------|
| `docker compose stop` の後に `fetch` を実行する | 終了コード `3`。公式DBへのリクエストは送られない |
| `fetch --interval 0.5` | 終了コード `2`。下限 1.0 秒のエラーメッセージ |
| `DATABASE_URL` を設定せず `--database-url` も付けずに実行する | 終了コード `2` |
| 実行中に Ctrl+C を押す | 終了コード `130`。サマリが出力され、コミット済みのページは残る |
