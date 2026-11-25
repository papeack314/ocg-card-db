# Phase 1: データモデル — 002 Effect IR

効果表現は2層で保持する。

1. **効果表現の文書** (Pydantic モデル、DB では JSONB): カード1枚分の正本。抽出・検証・正解データで共通。
2. **展開した表** (PostgreSQL): 検索・集計用。正本から機械的に作り直せる。

語彙 (enum) の値は英語の識別子とし、表示名 (日本語) は別に持つ。

## 1. 効果表現の文書

### 1.1 CardEffectIR (カード単位の正本)

| フィールド | 型 | 説明 |
|---|---|---|
| `ir_version` | int | 効果表現の形式のバージョン。形式を変えたら上げる |
| `cid` | int | 001 の `cards.cid` |
| `source_hash` | str | 抽出時の `cards.content_hash` |
| `summon` | SummonSpec | 召喚条件と素材条件 |
| `archetypes` | list[ArchetypeLink] | テーマ所属 |
| `name_aliases` | list[NameAlias] | 別のカード名として扱う効果 |
| `effects` | list[Effect] | 効果の一覧 (通常モンスターは空) |
| `activation_permits` | list[ActivationPermit] | 罠・速攻魔法の発動の許可 (「このカードの発動は手札からもできる」「セットしたターンでも発動できる」)。`where` (`hand` / `set_turn`)、`conditions`、`costs` (「LPを半分払って」) |
| `unsupported` | list[Unsupported] | 語彙で表現できなかった記述 |

### 1.2 Span (元テキストの範囲)

| フィールド | 型 | 説明 |
|---|---|---|
| `source` | `"text"` \| `"pendulum_text"` | どのテキストか |
| `start`, `end` | int | `[start, end)` の文字位置 (NFC 正規化後) |

効果表現の主要な要素 (Effect、Action、Restriction、MaterialSpec など) は、それぞれ `span: Span` を持つ。

### 1.3 Effect (効果1つ)

| フィールド | 型 | 説明 |
|---|---|---|
| `label` | str | `"1"`, `"2"`, …、ペンデュラム効果は `"P1"`。番号のない効果は `"0"` |
| `kind` | EffectKind | `ignition` (起動) / `trigger` (誘発) / `quick` (誘発即時) / `continuous` (永続) / `rule` (ルール上の効果) |
| `zones` | list[Zone] | 効果が有効なゾーン (`hand`, `monster_zone`, `spell_trap_zone`, `pendulum_zone`, `field_zone`, `gy`, `banished`, `deck`, `extra_deck`) |
| `frequencies` | list[Frequency] | 回数制限。**重なるものはすべて持つ** (「このカード名の①は1ターンに1度」と「表側表示で存在する限り1度だけ」→ 2件)。IR v1 の `frequency` (単数) は読み込み時に1件のリストとして扱う |
| `timing` | Timing \| null | 発動できるターン・フェイズ (`turn`, `phases`)。`opponent_turn_if`: 「（〜場合、この効果は相手ターンでも発動できる）」の条件 (空のリストは無条件)。`delayed_to`: 「次の自分スタンバイフェイズに発動できる」など、きっかけの後で発動する時点 |
| `events` | list[EventSpec] | 誘発のきっかけ (誘発・誘発即時のみ) |
| `conditions` | list[Condition] | 発動条件・適用条件 (状態に対する条件) |
| `costs` | list[Action] | コスト (「〜して発動できる」) |
| `actions` | list[Action] | 効果の処理 |
| `choices` | list[Choice] | ●で始まる選択肢 (選択肢ごとに処理の列を持つ)。選択肢ごとの回数制限は `Choice.frequency` |
| `restrictions` | list[Restriction] | 効果が課す制約 |
| `protections` | list[Protection] | 耐性 (1.12) |
| `replacements` | list[Replacement] | 置き換え効果 (1.12) |
| `lingering` | list[Lingering] | 一定期間続く効果を作る処理 (1.12) |
| `modifiers` | list[Modifier] | ルールの変更 (1.14): 戦闘、ダメージの変更、表側表示で1枚の制限、追加の通常召喚、相手ターンでも発動できる効果にする、など |
| `grants` | list[Grant] | 「以下の効果を得る」で付与する効果 (1.15)。条件 (●の数・リンク先の数など) ごとに、付与される効果を `Effect` として入れ子で持つ |
| `span` | Span | 効果全体の範囲 |

### 1.4 Frequency (回数制限)

| フィールド | 型 | 説明 |
|---|---|---|
| `scope` | `name_per_turn` \| `card_per_turn` \| `per_duel` \| `per_chain` \| `while_face_up_once` | 「このカード名の〜は1ターンに1度」/「1ターンに1度」/「デュエル中に1度」/「同一チェーン上では1度まで」/「表側表示で存在する限り1度」 |
| `count` | int | 回数 (通常1) |
| `shared_with` | list[str] | 回数を共有する効果のラベル (「いずれか1つしか」の場合) |

### 1.5 EventSpec (誘発のきっかけ)

| フィールド | 型 | 説明 |
|---|---|---|
| `event` | EventType | イベントの種類 (下記 1.11) |
| `subject` | Subject | `self` (このカード) または条件付きのカード群 (`filter` と `controller`) |
| `from_zone`, `to_zone` | Zone \| null | 移動を伴うイベントの移動元・移動先 |
| `cause` | `effect` \| `battle` \| `cost` \| `material` \| null | 原因の限定 (「効果で破壊された場合」など) |
| `as_material_for` | `fusion` \| `synchro` \| `xyz` \| `link` \| `ritual` \| null | 素材として墓地へ送られた場合の召喚方法 (「S素材として」→ synchro)。同時に誘発する効果の照合に使う |
| `by` | `self` \| `opponent` \| `any` \| null | 誰による出来事か (「相手によって」など) |

### 1.6 Action (処理・コスト)

| フィールド | 型 | 説明 |
|---|---|---|
| `verb` | Verb | `special_summon`, `normal_summon`, `send_to_gy`, `banish`, `add_to_hand`, `return_to_hand`, `return_to_deck`, `return_to_extra`, `draw`, `discard`, `destroy`, `equip`, `negate_activation`, `negate_effect`, `change_level`, `change_atk_def`, `change_position`, `take_control`, `place` (Pゾーン等に置く), `set`, `attach_material`, `detach_material`, `fusion_summon`, `synchro_summon`, `xyz_summon`, `link_summon`, `reveal`, `mill` (デッキの上から墓地へ), `gain_lp`, `damage`, `token_summon`, `treat_as` (〜として扱う), `change_effect` (効果を〜にする), `other` |
| `object` | Subject | 対象のカード群 (`self`、`triggering_card`、`triggering_effect`、または `filter` 付きのカード群) |
| `from_zones` | list[Zone] | 移動元 (複数可: 「手札・デッキ・墓地から」) |
| `to_zone` | Zone \| null | 移動先 |
| `controller` | `self` \| `opponent` \| `either` | 対象のコントローラー |
| `count` | Count | `{min, max}` (「1体」=1..1、「2体まで」=0..2、「可能な限り」=max null) |
| `targets` | bool | 対象を取るか |
| `optional` | bool | 「〜できる」(任意) か |
| `sequence` | `then` \| `also` \| null | 前の処理との関係 (「その後」=then、「さらに」=also) |
| `amount` | int \| null | 増減量・値・枚数 |
| `operation` | `increase` \| `decrease` \| `set` \| `halve` \| `double` \| `swap` \| null | `amount` の適用の仕方 (「アップ」「半分になる」「入れ替える」) |
| `per` | Quantity \| null | `amount` に掛ける数 (「属性の種類×300アップ」、「種族の種類の数だけドロー」) |
| `replaced_with` | list[Action] | `change_effect` の変更後の処理 (「その効果を『1枚ドローする』にする」) |
| `stat` | `atk` \| `def` \| `both` \| null | `change_atk_def` の対象の値 |
| `until` | `end_phase` \| `next_standby` \| `next_own_standby` \| `next_turn_end` \| null | 一時的な移動・変更の期限 (「エンドフェイズまで除外し」) |
| `group_any_of` | list[list[GroupConstraint]] | 選ぶカードの組の条件。内側のリストのいずれかを満たす (「同じ属性で種族が異なる2体、または同じ種族で属性が異なる2体」) |

`Count.per` (Quantity) は枚数の上限が数で決まる場合に使う (「相互リンク先のモンスターの数まで」、「ドローした数だけ」→ `previous_count`)。
| `span` | Span | |

### 1.7 Filter (述語木)

判別共用体 (`op` で区別)。

| `op` | 内容 |
|---|---|
| `and`, `or` | `args: list[Filter]` |
| `not` | `arg: Filter` |
| `card_type` | `values`: `monster` / `spell` / `trap` |
| `monster_type` | `values`: `normal`, `effect`, `fusion`, `ritual`, `synchro`, `xyz`, `link`, `pendulum`, `tuner`, `token`, … |
| `spell_trap_type` | `values`: `normal`, `quick_play`, `continuous`, `equip`, `field`, `ritual`, `counter` |
| `attribute` | `values`: 001 の `attributes.id` |
| `race` | `values`: 001 の `species.id` |
| `level`, `rank`, `link`, `atk`, `def` | `min`, `max` (どちらも任意) |
| `archetype` | `name`: テーマ名 (「『X』モンスター」) |
| `name` | `name`: カード名 (別名扱いを含めて照合する) |
| `name_mentions` | `name`: 「『X』のカード名が記された」 |
| `state` の位置の値 | `this_card` (このカード自身。「このカード以外」は `not`)、`in_this_link_zone` (このカードのリンク先)、`co_linked_with_this`、`in_extra_monster_zone` |
| `face_up`, `summoned_by` など | 状態に関する条件 (`summoned_by`: `link`, `synchro`, `special` など) |
| `same_as` | `property`, `ref`: 他の対象と同じ属性・種族・レベルなど (素材の組の条件にも使う)。`ref: previously_chosen` は同じ効果で以前に選んだもの (「同じカード名を再び宣言できない」「同じ属性のモンスターは除外できない」) |
| `unknown` | `span`: 語彙で表せない条件 (判定不能として扱う) |

### 1.8 SummonSpec と MaterialSpec (召喚条件・素材条件)

**SummonSpec**

| フィールド | 型 | 説明 |
|---|---|---|
| `normal_summonable` | bool | 通常召喚できるか |
| `special_summonable` | bool | 特殊召喚できるか (「このカードは特殊召喚できない」で false) |
| `special_only_by` | list[str] | 「〜でのみ特殊召喚できる」の方法 (`fusion_summon`、`own_effect` など) |
| `once_per_turn` | bool | 「自分は「このカード名」を１ターンに１度しか特殊召喚できない」 |
| `materials` | MaterialSpec \| null | EX モンスター・儀式モンスターの素材条件 |
| `alt_procedures` | list[Procedure] | 素材を使わない召喚の手順。`method`: `special_summon` (「〜を墓地へ送った場合に特殊召喚できる」)、`xyz_overlay`、`normal_summon_without_tribute` (「リリースなしで召喚できる」)、`tribute_summon` (「3体をリリースして召喚」「相手フィールドのモンスターをリリースして」、リリースは `costs`) |

**MaterialSpec**

| フィールド | 型 | 説明 |
|---|---|---|
| `method` | `fusion` \| `synchro` \| `xyz` \| `link` \| `ritual` | |
| `min`, `max` | int \| null | 素材の数 (「2体以上」= min 2, max null) |
| `slots` | list[MaterialSlot] | 1体ごとの条件 (「チューナー＋チューナー以外のモンスター1体以上」は2つのスロット) |
| `group` | list[GroupConstraint] | 素材の組に対する条件 (`contains`: 指定条件を満たすものを n 体含む。`zone` で取得元も指定できる (「手札と自分フィールドから1体ずつ」)、`all_different`: カード名/種族/属性が異なる、`all_same`: 同じ種族・属性、`levels_differ` など) |
| `extra_sources` | list[MaterialSource] | 素材を取得できる場所の拡張 (「手札のこのカードもS素材にできる」→ `{zone: hand, subject: self, applies_when: Filter}`、「手札のモンスター1体もL素材にできる」→ `{zone: hand, subject: cards, count: 1}`) |
| `only_from_zones` | list[Zone] | 素材の取得元の限定 (「フィールドの〜を素材として」) |
| `treat_as_tuner` | Filter \| null | 「〜をチューナーとして扱うことができる」 |
| `span` | Span | |

**MaterialSlot**: `filter: Filter`, `count: Count`。

### 1.9 Restriction (制約)

| フィールド | 型 | 説明 |
|---|---|---|
| `who` | `self` \| `opponent` \| `both` | 誰に対する制約か |
| `kind` | `cannot` \| `only` \| `limit` | 禁止か、限定か、回数の上限か (`limit` は `count` 回まで) |
| `action` | Verb \| `activate` \| `attack` \| `use_as_material` \| `change_position` \| `conduct_battle_phase` \| `declare` \| `equip` \| `set` | 何を (`declare`: 宣言、`conduct_battle_phase`: バトルフェイズを行う) |
| `subject` | Subject \| null | 制約を受ける特定のカード (「このカードは融合・X・L召喚の素材にできない」→ `ref: self`、「この効果で特殊召喚したモンスターは」→ `ref: previous_object`) |
| `material_for` | list[召喚方法] | `use_as_material` の召喚方法の限定 (空はすべて) |
| `filter` | Filter \| null | どのカードについて (`only` の場合は許されるカード) |
| `from_zones` | list[Zone] | 特殊召喚元の限定 (「EXデッキから」など) |
| `count` | int \| null | `limit` の回数 (「〜の効果を１度しか発動できない」) |
| `in_response_to` | Subject \| null | 応答の禁止 (「この発動に対して効果を発動できない」→ `ref: self`)。「無効化されない」はここではなく Protection で表す (1.12) |
| `duration` | `this_turn` \| `until_end_phase` \| `while_on_field` \| `while_condition` \| `next_turn_end` \| `this_chain` \| `permanent` | 継続期間 (`this_chain` はそのチェーンの間) |
| `condition` | Condition \| null | `while_condition` の条件 (「『ドラグニティ』カードを装備している限り」) |
| `span` | Span | |

### 1.10 ArchetypeLink と NameAlias

- **ArchetypeLink**: `name` (テーマ名), `relation` (`name_contains` / `treated_as` / `text_reference`)。
  テーマへの所属は、カード名に加えてルビ (`cards.ruby`) でも判定する (「予幻」のルビは「テオリアライズ」)。
- **NameAlias**: `name` (扱われるカード名), `zones` (有効なゾーン。「フィールド・墓地に存在する限り」)。

### 1.11 EventType (イベントの語彙と親子関係)

```text
summoned_or_special_summoned
├── normal_summoned
├── flip_summoned
└── special_summoned
    ├── fusion_summoned / synchro_summoned / xyz_summoned / link_summoned / ritual_summoned / pendulum_summoned
added_to_hand
├── drawn
└── added_to_hand_except_draw
    ├── searched (デッキから)
    └── returned_to_hand (フィールドから)
sent_to_gy
├── sent_to_gy_as_material
├── sent_to_gy_as_cost
└── destroyed_and_sent_to_gy
destroyed
banished
left_field
released
added_to_extra_deck
left_deck               (searched も親に持つ。「デッキから離れた場合」)
effect_activated        (subject に card_type / controller / includes_any の条件を持つ)
effect_resolving        (効果の処理時。発動を伴わずに適用する効果のきっかけ)
attack_declared
damage_step_end         (「ダメージステップ終了時」)
phase                   (params.phase: standby / main / battle / end)
```

親子関係は「子のイベントが起きたとき、親のイベントも起きた」とみなす包含関係である。
`destroyed_and_sent_to_gy` は `destroyed` の子でもある (多重の親を許す)。

### 1.12 Protection、Replacement、Lingering

- **Protection** (耐性): `subject` (守られるカード。既定はこのカード)、`against` (`effects` / `destroy_by_battle` /
  `destroy_by_effect` / `destroy` / `target_by_effect` / `target_by_attack` / `banish` / `release` /
  `negate_activation` / `negate_effect` / `battle_damage`)、`by` (`self` / `opponent` / `any`)、`activated_only` (「発動した効果」)、`source_filter`
  (「「獄神」以外の」→ `not`)、`times` (「１ターンに１度」)、`duration`。
  「この発動と効果は無効化されない」は `negate_activation` と `negate_effect` の耐性で表す。無効にする効果を
  チェーンして発動すること自体はでき、結果として無効にならないだけなので、発動の禁止 (Restriction) とは区別する。
- **Replacement** (置き換え): `subject`、`instead_of` (`sent_to_gy` / `destroyed` / `destroyed_by_battle` / `left_field`)、
  `to_zone` (代わりの行き先)、`action` (代わりに行う処理)、`duration`、`optional`。
- **Lingering** (一定期間続く効果): `events`、`actions`、`duration`。《増殖するG》の「特殊召喚する度にドロー」など。
- **Procedure** の `method` に `xyz_overlay` (「〜の上に重ねてX召喚する事もできる」) を加え、`overlay_on` に重ねる先の条件を持つ。

### 1.13 Quantity と Condition の追加

- **Quantity** (盤面で数える数): `of` (`cards` / `materials_used` (このカードの素材とした数) / `linked_monsters` /
  `co_linked_monsters` / `xyz_materials` / `distinct_attributes` / `distinct_races` / `distinct_names` /
  `distinct_types` (種類の数) / `own_attributes` (このカードの属性の数) / `counters` / `level` / `rank` / `link_rating`)、
  `subject` (数える対象)。`Action.per`、`Modifier.per`、`Condition` (kind `quantity`) で使う。
- **Condition.kind** に `quantity` (`quantity` が `count` の範囲: 「リンク先のモンスターが2体以上」)、
  `summoned_with_material` (「光属性モンスターを素材としてX召喚している」「自分フィールドのモンスターのみを素材として」)、
  `summoned_by` (「魔法カードの効果で」)、`activated_this_turn` を加えた。
- **EventSpec.by_effect_of**: きっかけを起こした効果のカードの条件 (「魔法カードの効果で融合召喚した場合」)。
- **Subject.includes_any** (list[Action]): `ref: triggering_effect` のとき、その効果が含む処理の型のいずれか
  (「以下のいずれかの効果を含む」→《灰流うらら》の3種、「デッキからカードを手札に加える効果を含む」)。
  照合の `responders` (下記) が、相手の効果の処理と動詞・移動元・移動先・対象の条件で照合する。
- **効果の変更**: 発動して変える形 (《暗黒界の龍神王 グラファ》《ファントム・オブ・ユベル》《試号閃刀姫－アマツ》
  「その効果は『…』となる」) は `quick` + `effect_activated` + `change_effect`。発動せずに処理時に変える形
  (《レイズ・ムーンの天 シエロ－ノーモアベット》) は `continuous` + `effect_resolving` + `change_effect`。

### 1.14 Modifier (ルールの変更)

処理 (Action) でも制約 (Restriction) でもない、継続的なルールの変更。`kind` で区別する。

| `kind` | 例 | 主な項目 |
|---|---|---|
| `piercing` / `direct_attack` / `attack_all` / `multiple_attacks` / `must_attack` | 貫通、直接攻撃、全体攻撃、複数回攻撃 (《ファイアウォール・ドラゴン・ダークフルード－ネオテンペスト》③)、攻撃の強制 | `subject` (得るモンスター)、`count` / `per`、`attack_targets` |
| `damage_zero` / `damage_halve` / `damage_double` / `damage_reflect` | 《冥王結界波》《金満で謙虚な壺》のダメージの変更、戦闘ダメージを相手が代わりに受ける | `damage_to`、`damage_type` (`battle` / `effect` / `any`)、`subject` |
| `unique_on_field` / `unique_per_type` | 《世海龍ジーランティス》「表側表示で1枚しか存在できない」、《センサー万別》 | `count`、`property` |
| `extra_normal_summon` | 《トロイメア・ゴブリン》の追加の通常召喚 | `subject` (召喚できるもの)、`count` |
| `quick_activation` | 《無垢なる芸術－「黄昏の変幻」》①「相手ターンでも発動できる効果になる」 | `subject` (効果を得るカード) |
| `normal_draw_count` | 通常のドローの枚数の変更 | `count` / `per` |
| `extra_material_source` | 「このカードをL素材とする場合、相手フィールドの〜も素材にできる」 | `material` (MaterialSource) |

共通の項目: `conditions`、`duration`、`span`。

### 1.15 Grant (付与する効果)

「〜によって以下の効果を得る」「〜は以下の効果を得る」。●ごと (しきい値ごと) に1件。

| フィールド | 型 | 説明 |
|---|---|---|
| `recipient` | Subject | 効果を得るカード (既定はこのカード。「このカードを素材としたモンスターは」など) |
| `condition` | Condition \| null | 付与の条件 (「2体以上：」→ `quantity` の `count.min = 2`) |
| `effects` | list[Effect] | 付与される効果。ラベルは `"1.1"`, `"1.2"`… で、それぞれが種類・回数制限・きっかけ・処理などを持つ |
| `duration` | | 継続期間 |

付与された効果は、検索・資源照合・展開した表 (`ir_effects` など) で通常の効果と同じに扱う
(`iter_effects` が入れ子の効果も順に返す)。《鎖龍蛇－スカルデット》《幻獄神メディクリウス》
《レイズ・ムーンの天 シエロ－ノーモアベット》の ① がこの形になる。

### 1.16 全件抽出で見つかった不足への追加 (IR v2)

| 項目 | 内容 | 例 |
|---|---|---|
| イベント | `damage_step_start` / `before_damage_calculation` / `damage_calculation` / `after_damage_calculation` / `battle_phase_end`、`summoning` (召喚・特殊召喚する際) | 《クリスタルウィング・シンクロ・ドラゴン》《拮抗勝負》《コズミック・ブレイザー・ドラゴン》 |
| `Choice.events` / `restrictions` / `lingering` | ●ごとのきっかけ・制約・一定期間の効果 | コズミック・ブレイザー、《レイズ・ムーンの朔 スクイーズ》 |
| `Action.condition` | 処理時に確かめる、その処理だけの条件 (「〜場合、さらに」) | 《聖王の粉砕》《霆王の閃光》 |
| `Condition.than` / `offset` / `compare` / `negate` | 2つの数の比較、否定の条件。`Quantity.of = excess` でその差 | 《マルチャミー・プルリア》 |
| `Subject.spot`、`Action.to_spot`、`Modifier.to_spot` | このカードの縦列・リンク先 | 《無限泡影》《トロイメア・ゴブリン》 |
| `Subject.ref = handled_by_this` | このカードの効果で特殊召喚・装備したカード | 《ヒステリック・パーティー》 |
| `Action.position` / `deck_position`、`Procedure.position` / `to_field` | 表示形式、デッキの上・下、リリースしたモンスターのコントローラーの場 | 《アマゾネス訓練生》《ラーの翼神竜－球体形》 |
| `Effect.mandatory` / `activator` | 強制効果か、発動するプレイヤー | 《ハーピィズペット幻竜》《ハーピィの狩場》 |
| 回数・期間 | `per_phase` / `per_attack`、`Timing.phase_moment`、`Restriction.duration = turns` (`turns`, `turns_of`)、Protection の `next_turn_end` | 《誘惑の鏡壁》《械刀婪魔皇断》《ハーピィ・レディ３》 |
| 数 | `total_atk` / `total_original_atk` / `total_level`、`operation = multiply` | 《赤き竜 ケッツァーコアトル》 |
| 期限・後で行う処理 | `Action.until` (`turn_end` 「ターン終了時まで」、`end_phase`、`next_turn_end_phase` など。コントロールの一時的な移動にも使う)、`Action.at` (「このターンのエンドフェイズに〜する」)、`Procedure.control_until` | 《心変わり》《エフェクト・ヴェーラー》《PSYフレームギア・γ》《ラーの翼神竜－球体形》 |
| 処理の細部 | `to_controller` (移動先の持ち主)、`random`、`ignore_summon_conditions`、`position: face_down`、召喚する処理の素材 `material_from` / `material_includes` | 《The Fallen ＆ The Virtuous》《マルチャミー・プルリア》《幻魔の扉》《拮抗勝負》《I：Pマスカレーナ》 |
| `Choice.costs` | ●ごとのコスト | 《The Fallen ＆ The Virtuous》 |
| 動詞 | `pay_lp`、`declare` (`declares`)、`negate_attack`、`negate_summon`、`end_battle_phase`、`skip_phase` (`phase`)、`place_counter` / `remove_counter` (`counter`)、`move_zone`、`look`、`copy_effects` | 《コズミック・サイクロン》《次元障壁》《コズミック・ブレイザー・ドラゴン》《No.60 刻不知のデュガレス》 |
| 処理の細部 (2) | `treated_as_summon` (「S召喚扱い」)、`equip_to`、`alternatives` (「〜か〜する」。検索・照合では通常の処理として扱い、番号は既存の処理の後に続ける)、`token` (トークンの名前と能力値)、`chooser`、`from_top`、`material_to`、`original`、`Count.values`、`Quantity.offset` / `divide_by`、数の種類 `lp_difference` / `damage` / `max_original_atk` | 《赤き竜》《ハールーン》《業神－不知火》《レッド・リブート》《烙印竜アルビオン》《強欲で金満な壺》 |
| 効果・制約など | `Effect.on_card_activation` (発動時の効果処理)、`Effect.choice_mode`、`Restriction.on_event` (召喚の成功時の応答の禁止)、`Subject.ref` の `battling` / `effects`、`EventSpec.excluding`、条件 `summoned_this_turn`、状態 `pendulum_summoned`、位置 `center_main_monster_zone` / `any_link_zone`、Protection の `this_battle` / `this_damage_calculation` | 《アルトメギア・メセナ－覚醒－》《レイズ・ムーンの望 スクイーズ－ジャックポット》《耀聖の波詩ディーナ》 |
| その他 | 制約の `direct_attack` / `add_to_hand_except_draw` / `select`、置き換えの `destroyed_by_effect` / `cost`、`Lingering.modifiers`、状態 `set_before_setters_next_turn` / `activated_from_set` | 《S：Pリトルナイト》《魔封じの芳香》《絶境なる獄神域－ヴィライア》 |

### 1.17 前文の規則

①より前にある規則の行のうち、召喚条件・回数制限・別名以外のもの (「このカードは融合・X・L召喚の素材にできない」、
「表側表示で1枚しか存在できない」) は、ラベル `"0"`・種類 `rule` の効果に制約・ルールの変更として持たせる。
処理やきっかけを持たない場合に限り、自動検証は前処理の効果の区切りにない `"0"` を許す。

### 1.18 Unsupported

`span` と `note` (なぜ表現できなかったか)。1件でもあれば要レビューとする (R9)。

## 2. 状態の遷移

```text
(未抽出) ──抽出成功・検証通過──→ extracted
   │       └─抽出成功・検証で問題──→ needs_review
   └──────抽出失敗──────────────→ failed

needs_review / extracted ──人手で承認・修正──→ reviewed
failed ──再抽出──→ extracted / needs_review / failed
任意の状態 ──カードテキストが変わった (source_hash ≠ cards.content_hash)──→ (未抽出) として再抽出の対象
抽出方法のバージョンを上げた ──→ reviewed 以外を再抽出の対象 (運用者が指示した場合)
```

## 3. PostgreSQL の表

`src/ocg_card_db/ir/schema.sql` に冪等な DDL として置く。001 の `cards` などの表を参照する。

| 表 | 主な列 | 説明 |
|---|---|---|
| `card_effect_irs` | `cid` PK → cards, `ir` jsonb, `ir_version`, `extractor_version`, `source_hash`, `status` (`extracted`/`needs_review`/`failed`/`reviewed`), `review_reasons` jsonb, `error` text, `model` text, `extracted_at`, `reviewed_at` | 正本と状態 |
| `ir_event_types` | `name` PK, `parent` (複数の親は別の行) | イベントの語彙 |
| `ir_effects` | `cid`, `label`, `kind`, `zones` text[], `frequency_scopes` text[], `span_start`, `span_end` | 効果 (付与された効果も `"1.1"` などのラベルで行になる)。IR v2 で `frequency_scope` を `frequency_scopes` に替えた |
| `ir_effect_events` | `cid`, `label`, `event`, `subject` jsonb, `from_zone`, `to_zone`, `cause` | 誘発イベント |
| `ir_actions` | `cid`, `label`, `seq`, `role` (`cost`/`action`/`choice`), `verb`, `from_zones` text[], `to_zone`, `controller`, `object` jsonb, `targets`, `optional` | 処理 |
| `ir_restrictions` | `cid`, `label`, `who`, `kind`, `action`, `filter` jsonb, `from_zones` text[], `duration` | 制約 |
| `ir_summon_materials` | `cid`, `method`, `min`, `max`, `spec` jsonb | 素材条件 |
| `ir_card_archetypes` | `cid`, `archetype`, `relation` | テーマ所属 |
| `ir_name_aliases` | `cid`, `alias`, `zones` text[] | 別名扱い |
| `ir_eval_runs` | `id`, `run_at`, `extractor_version`, `model`, `metrics` jsonb, `mismatches` jsonb, `cases` jsonb | 評価結果 |
| `ir_extraction_calls` | `id`, `run_id`, `started_at`, `duration_ms`, `model`, `cids` int[], `outcome` (`success`/`schema_error`/`cid_mismatch`/`rate_limited`/`overloaded`/`error`), `input_tokens`, `output_tokens`, `cache_read_tokens`, `cost_usd_equiv`, `error` text | `claude -p` の呼び出しごとの実績。見込みの計算 (FR-007) と SC-007 の検証に使う |

- 展開した表 (`ir_*`) は `cid` 単位で、正本の書き込みと同じトランザクションで削除・挿入する。
- `card_effect_irs` の `reviewed` の行は、`source_hash` が `cards.content_hash` と一致する限り上書きしない (FR-024)。

## 4. リポジトリで管理するファイル

| パス | 内容 |
|---|---|
| `pilot/pilot_set.yaml` | パイロット集合の定義 (テーマ名、カード名、汎用カードの一覧) |
| `evals/effect_ir/gold/<cid>.json` | 正解データ (CardEffectIR。カードテキストの文章は含めない) |
| `evals/effect_ir/cases.yaml` | 評価ケース (検索・照合の条件と期待するカード名) |
| `src/ocg_card_db/ir/prompts/` | 抽出の指示のテンプレート。見本 (few-shot) はリポジトリに文章を置かず、実行時に正解データとローカルDBのカードテキストを組み合わせて作る |

## 5. 方針の転換に伴う追加 (2026-11-25)

**IR v3 (実装済み)**: 語彙の固定 ([vocabulary.md](./vocabulary.md)) により、数値・選び方・位置の細部をタグ
`Effect.annotations` に移した。1.13〜1.16 に挙げた項目のうち、次のものは v3 にはない (v2 の文書は読み込み時に
タグへ変換する): 戦闘中の細かい時点のイベント (`battle_timing` に統合)、`Subject.ref = battling`、Protection の
`this_battle` / `this_damage_calculation`、`Restriction.turns` / `turns_of`、`per_phase` / `per_attack`、
`Timing.phase_moment`、`Action.chooser` / `random` / `original` / `note`、`operation` の `multiply` / `swap`、
`Quantity.offset` / `divide_by` と珍しい数の種類、`Count.values`、リンク先以外の位置と `Procedure.to_spot`、
動詞 `look` / `copy_effects` / `move_zone`、状態 `set_before_setters_next_turn` / `activated_from_set`、
`Effect.activator` / `choice_mode`、制約の `declare` / `select`、`EventSpec.excluding`、トークンの `atk` / `defense`。
対象の条件の「元々の」は `FStat.original` で持つ。

以下の表はすべて実装済み (`ir_card_patterns` は `ir inventory --save` で、`ir_extraction_runs` は `ir extract --budget` で書き込む)。

全カードに実行できるプロセスのために、次を加える (research R15、plan「方針の転換」、tasks Phase 9)。

| 追加するもの | 内容 |
|---|---|
| `src/ocg_card_db/ir/catalog.yaml` | 表現の型の目録。型の名前、文に当てる正規表現、対応する効果表現の要素 (項目 / 受け皿)、追加した語彙の版。カードテキストの文章は含めない |
| `Effect.annotations` (実装済み) | 受け皿 (構造を持たない型付きのタグ)。効果ごとに `pattern` (目録の型の名前) と `span` を並べる。要レビューの理由にせず、網羅率に数える。検索・照合では、判定不能な部分のある効果として示す |
| 表 `ir_card_patterns` | `cid`, `pattern`, `count`。カードのテキストに含まれる型。語彙の版を変えたときの再抽出の対象を決める |
| 表 `ir_extraction_runs` | 上限額を指定した実行ごとの記録 (`id`, `started_at`, `budget`, 回ごとの処理枚数・成功・要レビュー・失敗・換算額) |

これまでに追加した語彙の項目は、棚卸しの結果と「語彙の固定の基準」で見直す。使われない項目は受け皿に移す。
