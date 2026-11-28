# 道具の使い方 (シナジー探しのスキル)

すべてリポジトリのルートで `uv run ocg-card-db ir ...` として呼ぶ。接続情報は `.env` から読む。
1回の呼び出しは数秒。効果表現 (IR) があるのは《ビットロン》以降のカードと一部の古いカード (約6,100枚)。
IR のないカードはテキストの検索 (`ir text`) で扱う。

## カードを読む

- `ir show 名前 [名前 ...]`: 効果表現を読みやすい形で示す。`--text` でカードテキストも示す (細部は原文で確かめる)。
  名前が違うと候補を示す。
- `ir deck レシピ`: デッキレシピ (`evals/synergy/decks/*.yaml`、または保存した HTML) のカードと、IR の状態
  (`extracted` / `needs_review` / `IR なし`) を示す。`needs_review` は IR に表せなかった細部がある。
- `ir text '正規表現' [--limit N]`: 全カードの名前とテキストを検索する (IR のないカードも、新しい順)。
- `ir refs --card 名前`: テーマ、このカードが名前で指定するもの、このカード・テーマを指定するカード。

## 探す

- `ir search 'JSONのクエリ' [--limit N]`: 役割でカードを探す (下のクエリ形式)。
- `ir match --card 名前 --effect 番号 [--part action:N|cost:N|event|condition|effect] --direction D
  [--deck レシピ] [--context 名前 ...] [--restrict カード名:効果番号 ...] [--limit N]`: 照合。
  - `consumers`: 指定した処理が生む資源 (墓地に送ったカードなど) を使う効果
  - `producers`: 指定した効果の条件・きっかけ・対象を生む効果
  - `simultaneous`: 指定した誘発効果と同じ出来事で誘発し得る効果
  - `responders`: 指定した効果に応答する効果 (「〜を含む効果が発動した時」など)
  - 結果は順位の順。同じテーマ・名前の指定、`--deck` / `--context` のカードとのつながり、召喚できるかで上がり、
    `--restrict` の制約に反するカードは下がる。part の番号は `ir show` の「処理N」(action:N) とコスト (cost:1〜)。
- `ir materials --card 名前 [--card ...] [--copies N] [--restrict ...] [--deck レシピ] [--all]`:
  指定した手札・盤面のカードを素材にできるEXモンスター。指定したカードだけで召喚できるか (各カード
  `--copies` 枚、盤面なら1)、重ねてX召喚できるか、制約に反するか、デッキとのつながりを示す。

## RoleQuery (クエリ形式)

YAML または JSON。すべての項目は任意で、指定した項目の and で絞り込む。`card` はカード単位の条件、
`effect` は「同じ1つの効果がすべて満たす」条件である。

```yaml
card:
  filter:                     # data-model 1.7 の Filter (カードの基本属性・テーマ所属)
    op: and
    args:
      - { op: monster_type, values: [synchro] }
      - { op: level, min: 5, max: 5 }
  summon:
    method: synchro
    generic_materials: true   # 素材の条件にテーマ名・カード名の指定がない
    group_contains: null      # 例: { op: monster_type, values: [tuner] }
effect:
  kind: [trigger]
  event:                      # 親子関係を考慮して照合する (FR-041)
    event: special_summoned
    subject: self
  action:                     # いずれかの処理 (コストを含めるかは role で指定)
    role: action              # action / cost / any
    verb: special_summon
    from_zones: [gy]
    to_zone: monster_zone
    object_filter: { op: monster_type, values: [tuner] }
  restriction:
    kind: only
    action: special_summon
    duration: this_turn
  frequency: while_face_up_once   # 回数制限のいずれかがこの種類 (IR v2)
  modifier:                   # ルールの変更 (data-model 1.14、IR v2)
    kind: damage_zero
    damage_to: opponent       # 省略可。both の変更にも一致する
```

付与された効果 (data-model 1.15、ラベル `"1.1"` など) も通常の効果と同じに検索・照合の対象になる。

## 語彙 (クエリで使う値)

### ゾーン (zones)

`hand` 手札, `deck` デッキ, `extra_deck` EXデッキ, `field` フィールド, `monster_zone` モンスターゾーン, `spell_trap_zone` 魔法＆罠ゾーン, `field_zone` フィールドゾーン, `pendulum_zone` Pゾーン, `gy` 墓地, `banished` 除外, `xyz_material` X素材

### 動詞 (verb)

`special_summon` 特殊召喚する, `normal_summon` 召喚する, `send_to_gy` 墓地へ送る, `banish` 除外する, `add_to_hand` 手札に加える, `return_to_hand` 手札に戻す, `return_to_deck` デッキに戻す, `return_to_extra` EXデッキに戻す, `draw` ドローする, `discard` 手札を捨てる, `destroy` 破壊する, `equip` 装備する, `negate_activation` 発動を無効にする, `negate_effect` 効果を無効にする, `change_level` レベルを変更する, `change_atk_def` 攻撃力・守備力を変更する, `change_position` 表示形式を変更する, `take_control` コントロールを得る, `place` 置く, `set` セットする, `attach_material` X素材にする, `detach_material` X素材を取り除く, `fusion_summon` 融合召喚する, `synchro_summon` S召喚する, `xyz_summon` X召喚する, `link_summon` L召喚する, `reveal` 相手に見せる, `mill` デッキの上から墓地へ送る, `release` リリースする, `gain_lp` LPを回復する, `damage` ダメージを与える, `token_summon` トークンを特殊召喚する, `treat_as` 〜として扱う, `change_effect` 効果を〜にする, `pay_lp` LPを払う, `declare` 宣言する, `negate_attack` 攻撃を無効にする, `negate_summon` 召喚を無効にする, `end_battle_phase` バトルフェイズを終了する, `skip_phase` フェイズをスキップする, `place_counter` カウンターを置く, `remove_counter` カウンターを取り除く, `other` その他

### イベント (event)

`summoned_or_special_summoned` 召喚・特殊召喚した, `normal_summoned` 召喚した, `flip_summoned` 反転召喚した, `special_summoned` 特殊召喚した, `fusion_summoned` 融合召喚した, `synchro_summoned` S召喚した, `xyz_summoned` X召喚した, `link_summoned` L召喚した, `ritual_summoned` 儀式召喚した, `pendulum_summoned` P召喚した, `added_to_hand` 手札に加わった, `drawn` ドローした, `added_to_hand_except_draw` ドロー以外の方法で手札に加わった, `searched` デッキから手札に加わった, `returned_to_hand` フィールドから手札に戻った, `sent_to_gy` 墓地へ送られた, `sent_to_gy_as_material` 素材として墓地へ送られた, `sent_to_gy_as_cost` コストとして墓地へ送られた, `destroyed_and_sent_to_gy` 破壊され墓地へ送られた, `destroyed` 破壊された, `banished` 除外された, `left_field` フィールドから離れた, `released` リリースされた, `added_to_extra_deck` EXデッキに加わった, `left_deck` デッキから離れた, `effect_activated` 効果が発動した, `effect_resolving` 効果の処理時, `attack_declared` 攻撃宣言した, `battle_damage` 戦闘ダメージを与えた・受けた, `battle_timing` 戦闘中の時点 (ダメージ計算・バトルフェイズ終了時など), `summoning` 召喚・特殊召喚する際, `phase` フェイズになった, `set` セットされた, `targeted` 効果・攻撃の対象になった, `equipped` 装備された, `materials_detached` X素材が全て取り除かれた, `placed` 魔法＆罠ゾーンに置かれた

### フィルターの op

`and`, `archetype`, `atk`, `attribute`, `card_type`, `def`, `different_from`, `level`, `link`, `monster_type`, `name`, `name_mentions`, `not`, `or`, `pendulum_scale`, `race`, `rank`, `same_as`, `spell_trap_type`, `state`, `unknown`

値の例: `{op: attribute, values: [風属性]}`、`{op: race, values: [機械族]}`、`{op: monster_type, values: [tuner]}`、`{op: card_type, values: [monster]}`、`{op: archetype, name: ハーピィ}`、`{op: level, min: 5, max: 5}`
