# 効果表現 (IR) のデータのダンプ

`effect-ir-2026-11-28.sql.gz` は、2026-11-28 時点の IR のテーブル13個 (`card_effect_irs` と `ir_*`) の
`pg_dump` (データとスキーマ、所有者なし)。カードテキストは含まない (span は位置だけ)。

- 中身: 《ビットロン》以降のカードとパイロット集合など約6,100枚の効果表現、抽出の実行記録、評価の記録。
- 戻し方 (カードのテーブル `cards` などが既にある DB に):

```bash
zcat dumps/effect-ir-2026-11-28.sql.gz | docker compose exec -T db sh -c 'psql -U $POSTGRES_USER -d $POSTGRES_DB'
```

経緯: シナジー探しの測定 (evals/synergy/runs/2026-11-28.md) で、IR ありとテキスト検索のみの差がほとんど
出なかったため、以後の作業は IR を使わない方針にした (運用者、2026-11-28)。IR の実装とこのダンプは
ブランチ `002-effect-ir` に残す。
