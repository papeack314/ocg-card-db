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

## ローカルDBの操作

```sh
docker compose down             # 停止 (データは残る)
docker compose up -d --wait     # 再起動
docker compose down -v          # 停止してデータも削除

docker compose exec db psql -U ocg -d ocg_card_db -c "select count(*) from cards"
```

テーブル構成は [データモデル](specs/001-fetch-card-data/data-model.md) を参照してください。
区分マスタの ID は公式DBの検索フォームの値と同じです。

## 効果の構造化表現 (Effect IR)

カードテキストを効果ごとに構造化し (誘発イベント、コスト、処理、制約、素材条件など)、
役割での検索と、効果が生む資源と使う資源の照合に使います。設計は [specs/002-effect-ir](specs/002-effect-ir/) を参照してください。

前提: 抽出には [Claude Code](https://claude.com/claude-code) の非対話モード (`claude -p`) を使います。
ログイン済みであれば API キーは不要です。呼び出しはプランの利用枠を消費します。

```sh
uv run ocg-card-db ir extract --dry-run        # パイロット集合 (pilot/pilot_set.yaml) の対象と見込み
uv run ocg-card-db ir extract --card "死者蘇生" # 個別のカードを抽出 (実行前に確認あり)
uv run ocg-card-db ir extract                  # パイロット集合を抽出。利用枠で止まったら再実行で再開 (終了コード 4)
uv run ocg-card-db ir status --state needs_review

uv run ocg-card-db ir review export --state needs_review --out /tmp/ir-review
uv run ocg-card-db ir review import /tmp/ir-review/*.json --as-gold   # 確認済みにし、正解データにも保存

uv run ocg-card-db ir eval --strict            # 正解データ (evals/effect_ir/gold) と評価ケースで評価

uv run ocg-card-db ir inventory --save         # 表現の型を棚卸しし、カードごとの型を記録 (モデルは呼ばない)
uv run ocg-card-db ir extract --reextract patterns --pattern pay_lp --dry-run  # その型を含むカードだけ
uv run ocg-card-db ir extract --budget 10       # 換算 $10 の範囲で、確認なしで回に分けて実行 (利用枠の上限では待って再開)

uv run ocg-card-db ir search query.yaml        # 役割検索 (形式は contracts/query-api.md)
uv run ocg-card-db ir match --card "業神－不知火" --effect 2 --part event --direction producers
```

- テキストに変更のないカードは再抽出しません。抽出の指示やスキーマを変えた後は `--reextract all-unreviewed` を使います。
- 正解データとレビュー用のファイルにはカードテキストの文章を含めません (元テキストの位置だけを持ちます)。
- オプションと終了コードは [CLI 契約](specs/002-effect-ir/contracts/cli.md) を参照してください。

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
