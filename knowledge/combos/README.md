# combos: 展開ルートの探索

デッキごとに、展開ルートの知見と、それを測ったコードを置く場所。`combo-knowledge` スキル
([.claude/skills/combo-knowledge/SKILL.md](../../.claude/skills/combo-knowledge/SKILL.md)) が読み書きする。
置き方・数え方・モデルの作り方はスキルに書いてある。

| デッキ | 分かっていること | モデル |
|---|---|---|
| [イビルツイン](イビルツイン/README.md) | 新カード込みの1枚初動のルート8本 (うち《シーザー》で終わる形3本)、手札誘発を受けた後の残り、初手100組の平均 | あり (自分の1ターン目＋相手ターンの妨害) |

共通のコード (標準ライブラリだけで動く):

- [search.py](search.py): 簡易モデルの上の探索。最大の盤面 (`best`)、手札誘発を1枚受けた後の残り (`hits`)、
  ランダムな初手の平均 (`hands`・`table`)、保存したルートの確認 (`check`)。
- [engine.py](engine.py): 保存したルートを `ocgsim` (ルールエンジン) で再生する (`home`・`check`)。

マリンセスの簡易モデルは、このフォルダにはない (ブランチ `feature-exp/combo-search` の `experiments/combo_search/`)。
