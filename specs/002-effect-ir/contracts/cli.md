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
ocg-card-db ir extract [--pilot PATH] [--card NAME ...] [--since-card NAME] [--model NAME] [--batch-size N]
                       [--concurrency N] [--reextract {changed,all-unreviewed,patterns}]
                       [--pattern NAME ...] [--budget USD] [--round-calls N] [--wait-minutes M]
                       [--max-waits N] [--yes] [--dry-run]
```

| オプション | 既定 | 説明 |
|---|---|---|
| `--pilot PATH` | `pilot/pilot_set.yaml` | パイロット集合の定義 |
| `--card NAME` | なし | 個別のカード名 (複数指定可)。指定時は `--pilot` を使わない |
| `--since-card NAME` | なし | このカード以降に登録されたカード (cid が以上) を新しい順に対象にする。`--card` とは併用できない |
| `--model NAME` | `opus` | `claude -p` に渡すモデル名 |
| `--batch-size N` | 5 | 1回の呼び出しで処理するカード数 |
| `--concurrency N` | 2 | 同時に実行する呼び出しの数 |
| `--reextract` | `changed` | `changed`: 未抽出・テキスト変更・失敗のカードのみ。`all-unreviewed`: 確認済み以外すべて (抽出方法を変えたとき)。`patterns`: `--pattern` の型を含むカードだけ (語彙の版を変えたとき。FR-053) |
| `--pattern NAME` | なし | `--reextract patterns` の型の名前 (目録の `name`、複数指定可)。先に `ir inventory --save` でカードごとの型を記録しておく |
| `--budget USD` | なし | 利用枠の換算額の上限。指定すると確認なしで、`--round-calls` 回ずつの回に分けて自律的に実行する (FR-055)。各回の前に、直近の実績の平均で残りの上限に収まるかを確かめる |
| `--round-calls N` | 10 | 1回あたりの呼び出し数 (`--budget` のとき) |
| `--wait-minutes M` | 30 | 利用枠の上限・過負荷で止まったとき、待ってから残りで再開するまでの分数 (`--budget` のとき) |
| `--max-waits N` | 16 | 待って再開する回数の上限 (`--budget` のとき) |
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
6. `--dry-run` では、全カード (効果のあるカード) を抽出する場合の見込みも表示する (FR-057)。
7. `--budget` のときは、回ごとに処理枚数・成功・要レビュー・失敗・呼び出し数・換算額・累計を1行ずつ表示し、
   `ir_extraction_runs` に記録する (FR-056)。上限額に達した、または待つ回数の上限に達したら終了コード4で終わり、
   残りの枚数を表示する。同じコマンドを再実行すると残りから続ける。

**出力例**

```text
対象: 382 枚 (抽出 371 枚 / 効果なしのため規則のみ 11 枚)、見込み: 呼び出し 75 回・約 40 分
続行しますか? [y/N] y
抽出中 ━━━━━━━━━━━━━━━━━━━━ 382/382
完了: 成功 301 / 要レビュー 68 / 失敗 2 / 変更なし 0 (11 枚は規則のみ)
```

## `ir inventory`

言語モデルを呼ばずに、カードテキストを表現の型の目録 (`src/ocg_card_db/ir/catalog.yaml`) に照らして棚卸しする (FR-050)。

```text
ocg-card-db ir inventory [--catalog PATH] [--pilot-only | --card NAME ...] [--out DIR] [--top N] [--save]
```

| オプション | 既定 | 説明 |
|---|---|---|
| `--catalog PATH` | 同梱の目録 | 表現の型の目録 |
| `--pilot-only` / `--card` | 全カード | パイロット集合だけ、または指定カードだけを対象にする |
| `--out DIR` | `~/.cache/ocg-card-db/inventory` | 集計 (`summary.json`、カードテキストを含まない) と当たらない言い回しの一覧 (`fragments.tsv`、カードテキストを含む) の書き出し先。リポジトリの外を指定する |
| `--top N` | 500 | 言い回しの一覧の件数 |
| `--save` | なし | カードごとの型を `ir_card_patterns` に記録する (全カードのときだけ。`--reextract patterns` に使う) |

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

## `ir show`

カードの効果表現を読みやすい形で表示する (LLM の道具、人の確認用)。

```text
ocg-card-db ir show NAME [NAME ...] [--text] [--json]
```

- 表示は IR に基づく (検索・照合が使うものと同じ)。効果ごとの種類・回数制限・きっかけ・条件・コスト・処理・制約・
  ルールの変更・タグ、カードの素材の条件と召喚の手順、未対応の記述を示す。
- `--text` でカードテキストも表示する。見つからない名前には、名前を含むカードを候補として示す (終了コード 2)。
- `ir search` と `ir match` の `--no-text` は、カードテキストの該当箇所を表示しない (IR だけで判断するとき)。

## `ir materials` / `ir text` / `ir refs` (LLM の道具、docs/strategy/synergy-agent.md M1)

```text
ocg-card-db ir materials --card NAME [--card NAME ...] [--copies N] [--restrict NAME:LABEL ...]
                         [--context NAME ...] [--all] [--limit N] [--json]
ocg-card-db ir text PATTERN [--limit N]
ocg-card-db ir refs --card NAME [--limit N]
```

- `materials`: 指定したカード (手札・盤面) を素材にできるEXモンスター。指定したカードだけで召喚できるか
  (各カード `--copies` 枚、既定1)、指定したカードに重ねてX召喚できるか (判定できないものは別に示す)、
  `--restrict` の制約で特殊召喚できないか、`--context` のデッキのカードとテーマ・名前でつながるかを示す。
  既定では召喚できる・重ねて出せるものだけを表示し、`--all` で素材にできるもの全てを表示する。
  召喚の判定は素材の枠の条件、レベル・ランク・リンクの数、「〜を含む」「カード名が異なる」を見る。
- `text`: 全カード (IR のないカードも) の名前とテキストを正規表現で検索し、新しい順に示す。IR のないカードには
  「IR なし」と示す。
- `refs`: カードのテーマ、カードが名前で指定する名前・テーマ、このカード・テーマを指定するカードを示す。

## `ir match`

資源照合 (FR-042〜FR-044, US4)。

```text
ocg-card-db ir match --card NAME --effect LABEL [--part {action:N,cost:N,event,condition}]
                     [--direction {consumers,producers,simultaneous,responders}]
                     [--context NAME ...] [--restrict NAME:LABEL ...] [--limit N] [--json]
```

- `consumers`: 指定した処理が生む資源を使う効果を探す。
- `producers`: 指定した効果が必要とする資源 (条件・コストの対象・誘発イベント) を生む効果を探す。
- `simultaneous`: 指定した誘発効果と同じゲーム上の出来事で誘発し得る効果を探す。
- 結果には、一致の種類 (`必ず満たす` / `満たし得る` / `判定不能`) と、一致した項目の対応を表示する。
- 結果は順位付け (research R16) の順に表示し、点数と根拠 (同じテーマ、名前の指定、文脈のカードだけで召喚
  できる) を添える。`--context` には文脈のカード (デッキやエンジン) を指定する。`--limit` は順位付けの後に適用する。
  `--json` は各結果に `score` と `signals` を含める。
- `--restrict カード名:効果番号` は、展開で使った効果の制約を渡す。制約で特殊召喚できないカードは順位を下げ、
  根拠に示す (除外はしない)。
