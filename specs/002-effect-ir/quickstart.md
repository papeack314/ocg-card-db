# Quickstart: 002 Effect IR の検証手順

端から端まで動作することを確かめる手順。コマンドの詳細は [contracts/cli.md](./contracts/cli.md)、
データの形は [data-model.md](./data-model.md) を参照する。

## 前提

- 001 の手順でローカルDBが起動し、カードが取り込まれている (`docker compose up -d`、`uv run ocg-card-db fetch`)。
- Claude Code がインストールされ、ログイン済みである (`claude -p "hello"` が応答を返す)。API キーは不要。
- `uv sync` で依存関係 (Pydantic を含む) が入っている。

## 1. 品質ゲートと単体テスト

```bash
uv run ruff format --check && uv run ruff check && uv run mypy && uv run pytest
```

期待: すべて成功する。単体テストは `claude` も DB も呼ばない。

## 2. パイロット集合の解決 (言語モデルを呼ばない)

```bash
uv run ocg-card-db ir extract --dry-run
```

期待: 対象件数 (約380枚)、見込みの呼び出し回数と所要時間が表示され、解決できない名前があれば一覧が出る。

## 3. 少数のカードで抽出を試す

```bash
uv run ocg-card-db ir extract --card "死者蘇生" --card "ドラグニティロード－ゲオルギアス" --card "業神－不知火" --yes
uv run ocg-card-db ir status --state needs_review
```

期待: 3枚が `extracted` または `needs_review` になる。ゲオルギアスの効果表現に、素材条件「チューナーを含む2体以上」、
②の条件付き制約、③のコスト (装備カードを墓地へ) が含まれる (US1 シナリオ5)。

## 4. 再実行で呼び出しが起きないこと

```bash
uv run ocg-card-db ir extract --card "死者蘇生" --yes
```

期待: 「変更なし 1」と表示され、`claude` は呼ばれない (SC-004)。

## 5. パイロット集合の全件抽出

```bash
uv run ocg-card-db ir extract
```

期待: 完了時に成功・要レビュー・失敗の件数が表示される。途中で終了コード4 (利用枠) で止まった場合は、
同じコマンドを再実行すると未完了のカードから再開する (FR-006, FR-008)。

## 6. レビューと正解データ

```bash
uv run ocg-card-db ir review export --state needs_review --out /tmp/ir-review
# エディタで JSON を修正する
uv run ocg-card-db ir review import /tmp/ir-review/*.json --as-gold
```

期待: 取り込んだカードが `reviewed` になり、`evals/effect_ir/gold/` に正解データが書き出される。
正解データのファイルにカードテキストの文章が含まれていない。

## 7. 評価

```bash
uv run ocg-card-db ir eval --strict
```

期待: 構成要素ごとの一致率が SC-003 の目標を満たし、評価ケース (SC-005) がすべて合格する。

## 8. 検索と照合の手動確認

```bash
uv run ocg-card-db ir match --card "業神－不知火" --effect 2 --part event --direction producers
uv run ocg-card-db ir match --card "燿ける聖詩の獄神精" --effect 3 --part event --direction simultaneous
```

期待: 1つ目に《神幻学都アルス＝マグナ》②が、2つ目に《焔聖騎士導－ローラン》①と《業神－不知火》①が、
一致の根拠とともに表示される。応答は5秒以内 (SC-006)。
