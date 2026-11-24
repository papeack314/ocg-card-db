# CLI 契約: `ocg-card-db ir`

001 の `ocg-card-db` に `ir` サブコマンド群を追加する。接続情報は 001 と同じく `DATABASE_URL` (環境変数または `.env`) から読む。
利用者向けのメッセージは日本語、終了コードは下表のとおりとする。

| 終了コード | 意味 |
|---|---|
| 0 | 成功 (要レビュー・失敗のカードがあっても、処理自体が完走すれば 0) |
| 1 | 処理中のエラー |
| 2 | 入力の誤り (存在しないカード名、定義ファイルの形式違反、接続情報がないなど。001 の EXIT_USAGE と同じ) |
| 3 | DB に接続できない (001 の EXIT_DB_UNAVAILABLE と同じ) |
| 4 | 抽出を途中で停止した (利用枠の上限・過負荷。再実行で再開できる) |
| 5 | 評価で評価ケースが1件以上不合格 (`ir eval --strict` のとき) |
| 130 | 利用者による中断 (Ctrl-C) |

## `ir extract`

パイロット集合または指定カードの効果表現を抽出して格納する (FR-001〜FR-008, FR-020〜FR-022)。

```text
ocg-card-db ir extract [--pilot PATH] [--card NAME ...] [--model NAME] [--batch-size N]
                       [--concurrency N] [--reextract {changed,all-unreviewed}] [--yes] [--dry-run]
```

| オプション | 既定 | 説明 |
|---|---|---|
| `--pilot PATH` | `pilot/pilot_set.yaml` | パイロット集合の定義 |
| `--card NAME` | なし | 個別のカード名 (複数指定可)。指定時は `--pilot` を使わない |
| `--model NAME` | `opus` | `claude -p` に渡すモデル名 |
| `--batch-size N` | 5 | 1回の呼び出しで処理するカード数 |
| `--concurrency N` | 2 | 同時に実行する呼び出しの数 |
| `--reextract` | `changed` | `changed`: 未抽出・テキスト変更・失敗のカードのみ。`all-unreviewed`: 確認済み以外すべて (抽出方法を変えたとき) |
| `--yes` | なし | 実行前の確認を省略する |
| `--dry-run` | なし | 対象と見込みを表示して終了する (言語モデルを呼ばない) |

**動作**

1. 定義を解決し、解決できない名前があれば一覧を表示して終了コード2で終わる。
2. 対象件数 (うち言語モデルを呼ぶ件数)、見込みの呼び出し回数と所要時間を表示し、確認を求める (FR-007)。
   所要時間と利用枠の換算額は `ir_extraction_calls` の直近の実績 (同じモデル) の平均から計算し、実績がなければ既定値
   (1回60秒) を使って「推定 (実績なし)」と明示する。
3. 進捗バー (処理済み件数/全体) を表示しながら抽出する (FR-004)。カードごとに結果を即時に格納する (FR-006)。
4. 利用枠の上限・過負荷を検出したら、新しい呼び出しを止め、実行中の呼び出しの結果を格納してから終了コード4で終わる (FR-008)。
5. 最後に、成功・要レビュー・失敗・対象外 (変更なしで飛ばした) の件数を表示する。

**出力例**

```text
対象: 382 枚 (抽出 371 枚 / 効果なしのため規則のみ 11 枚)、見込み: 呼び出し 75 回・約 40 分
続行しますか? [y/N] y
抽出中 ━━━━━━━━━━━━━━━━━━━━ 382/382
完了: 成功 301 / 要レビュー 68 / 失敗 2 / 変更なし 0 (11 枚は規則のみ)
```

## `ir status`

```text
ocg-card-db ir status [--pilot PATH] [--state {extracted,needs_review,failed,reviewed,stale}]
```

状態ごとの件数と、指定した状態のカード一覧 (カード名、理由) を表示する。`stale` はテキストが変わったカード。

## `ir review export` / `ir review import`

人手レビュー (FR-023, FR-024, US5)。

```text
ocg-card-db ir review export (--card NAME | --state needs_review) --out DIR
ocg-card-db ir review import PATH... [--as-gold]
```

- `export`: カードごとに `<cid>.json` (効果表現) を書き出し、元テキストと要レビューの理由を画面に表示する。
  元テキストはファイルに書かない (ファイルは正解データとしてリポジトリに置かれる可能性があるため)。
- `import`: 検証 (Pydantic) に通ったものを `reviewed` として格納する。`source_hash` が現在のテキストと違えば拒否する。
  `--as-gold` を付けると、同じ内容を `evals/effect_ir/gold/<cid>.json` にも書き出す。

## `ir eval`

正解データとの比較と評価ケースの実行 (FR-030〜FR-033, US2)。

```text
ocg-card-db ir eval [--gold DIR] [--cases PATH] [--strict] [--json]
```

- 構成要素ごとの一致率、不一致の一覧 (カード名・効果ラベル・構成要素)、評価ケースの合否、前回の結果との差分を表示する。
- 結果は `ir_eval_runs` に保存する。`--json` で機械可読な形でも出力する。

## `ir search`

役割検索 (FR-040, FR-041, FR-044, US3)。条件は YAML/JSON のファイルまたは文字列で渡す (形式は [query-api.md](./query-api.md))。

```text
ocg-card-db ir search QUERY_FILE_OR_JSON [--limit N] [--json]
```

結果は、カード名・一致した効果のラベル・一致の根拠・元テキスト (ローカルDBから表示) を並べる。

## `ir match`

資源照合 (FR-042〜FR-044, US4)。

```text
ocg-card-db ir match --card NAME --effect LABEL [--part {action:N,cost:N,event,condition}]
                     [--direction {consumers,producers,simultaneous}] [--limit N] [--json]
```

- `consumers`: 指定した処理が生む資源を使う効果を探す。
- `producers`: 指定した効果が必要とする資源 (条件・コストの対象・誘発イベント) を生む効果を探す。
- `simultaneous`: 指定した誘発効果と同じゲーム上の出来事で誘発し得る効果を探す。
- 結果には、一致の種類 (`必ず満たす` / `満たし得る` / `判定不能`) と、一致した項目の対応を表示する。
