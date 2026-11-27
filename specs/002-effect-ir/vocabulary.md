# 語彙の固定の案 (T067、2026-11-25)

**状態**: 確定 (2026-11-25、運用者が4節の3点を案のとおり承認)。IR v3 として実装済み

**根拠**: 全カードの棚卸し (14,408枚・59,231文、目録の版 1)、保存済みの抽出結果 (298枚) での使用数、
検索・照合の処理 (`query.py`、`filters.py`) が読む項目、spec FR-052a の線引き

## 1. 線引きの規則

1. **項目で持つ**: 検索・照合が使う部分 (動詞、移動元・移動先、対象の条件、イベント、制約、回数制限、ルールの変更、
   効果の中身の条件) と、チェーン・資源・素材の判断に効く部分 (強制効果か、発動時の効果処理か、応答の禁止、
   一時的な移動の期限、コントロールの移動、トークンのレベル・種族・属性、素材の取得元など)。
2. **タグにする**: 数値・選び方・位置の細部。全カードでの出現枚数に関わらず、汎用カードでもタグでよい。
3. **出現枚数の基準**: 1・2 のどちらにも当たらない構造の概念は、全カードで100枚以上なら項目、それ未満ならタグ。
4. **メモ書きを廃止する**: 処理の `note` は不足を隠すので廃止する。項目でもタグでも表せない記述は「未対応の記述」
   にして要レビューにする。動詞の `other` も同様に未対応の記述として扱う。

## 2. 項目からタグに移すもの

枚数は全カードの棚卸しでの出現枚数 (型の分類は粗いので目安)。

| 現在の項目 | 移す先のタグ | 枚数 | 理由 |
|---|---|---:|---|
| イベントの戦闘中の細かい時点 (`damage_step_start`、`before_damage_calculation`、`damage_calculation`、`after_damage_calculation`、`damage_step_end`、`battle_phase_end`) | イベントは `battle_timing` (項目) にまとめ、正確な時点を `battle_timing_point` (タグ) にする | 298〜2,818 | 「戦闘中に誘発する効果」としては検索できる。正確な時点は仕様の範囲外 (ダメージステップ中の詳細) |
| `Subject.ref = battling`、Protection の期間 `this_battle` / `this_damage_calculation` | `battle_scope` | (上に含む) | 同上 |
| 制約の期間の `turns` / `turns_of` (「相手ターンで数えて2ターン」) | `duration_counted_in_turns` (期間は `turns` のまま) | 13 | 数え方の細部 |
| 回数制限の `per_phase` / `per_attack` | `frequency_per_phase` / `frequency_per_attack` | 数枚 | 回数の細部 |
| `Timing.phase_moment` (フェイズの開始時・終了時) | `phase_moment` | 数十 | 時点の細部 |
| `Action.chooser` (相手が選ぶ) | `chooser` | 31 | 選び方の細部 |
| `Action.random` | `random` | 173 | 選び方の細部 |
| `Effect.choice_mode` (`all_applicable` / `up_to`) | `choice_mode` (`one` は既定のまま項目) | 数十 | 選び方の細部 |
| `Action.operation` の `multiply` / `swap`、`Action.original` | `stat_multiply` / `stat_swap` / `original_value` | 55〜786 | 数値の細部 (攻撃力の値は検索・照合で使わない) |
| `Quantity.of` の `max_original_atk` / `lp_difference` / `damage` / `distinct_types` / `own_attributes` / `total_*` | `quantity_detail` (数える対象の名前を型に含める) | 38〜698 | 数値の細部。`cards` / `materials_used` / `linked_monsters` / `co_linked_monsters` / `xyz_materials` / `distinct_attributes` / `distinct_races` / `distinct_names` / `previous_count` / `excess` は項目のまま (付与の条件・枚数の上限に使う) |
| `Quantity.offset` / `divide_by`、`Count.values` | `count_detail` | 2〜数十 | 数値の細部 |
| 位置の `center_main_monster_zone` / `any_link_zone` / `extra_monster_zone` / `main_monster_zone` / `this_column`、`Procedure.to_spot`、動詞 `move_zone` | `zone_spot` | 28〜101 | 位置の細部。`this_link_zone` (リンク先) はリンクの展開に効くので項目のまま |
| 状態の `set_before_setters_next_turn` / `activated_from_set` | `set_timing` | 数十 | 時点の細部 (制約・無効そのものは項目) |
| 動詞 `look` (確認する・めくる) / `copy_effects` | `look` / `copy_effects` | 12〜268 | 資源の移動を伴わない |
| `Effect.activator` (召喚したプレイヤーが発動する) | `activator` | 数枚 | 発動する人の細部 |
| 制約の行為 `declare` / `select` (同じものを再び選べない) | `repeat_lock` | 数枚 | 選び方の細部 |
| `EventSpec.excluding` (ドロー以外で) | `event_excluding` | 2 | イベントの細部 |
| トークンの `atk` / `defense` | `token_stats` | (トークン342枚の一部) | 数値の細部。名前・レベル・種族・属性は項目のまま (素材の判断に使う) |

タグの型の一覧 (目録の `kind: tag`) に、上の名前を加える。既にあるタグ (Pスケール、リンクマーカー、チェーンの順番、
コイントス・サイコロ、勝利条件、「〜を失う」) はそのまま。

## 3. 項目のまま残すもの (使用が少なくても)

| 項目 | 枚数 | 理由 |
|---|---:|---|
| 回数制限のリスト (名称ターン1、表側表示で1度だけ、同一チェーン、デュエル中1度) | 33〜6,555 | 回数制限 (運用者の指摘: ファイアウォール・ドラゴン) |
| 付与する効果 (`grants`) と付与の条件 (`quantity`) | 321 | 検索・照合の対象 (付与された効果も検索する) |
| ルールの変更 (`modifiers`: 貫通、直接攻撃、複数回攻撃、攻撃の強制、ダメージの変更、1枚の制限、追加の通常召喚、相手ターンでも発動できる、通常のドローの枚数、素材の取得元) | 31〜207 | 検索が読む |
| 効果の中身の条件 (`includes_any`)、処理時のきっかけ (`effect_resolving`)、効果の変更 (`change_effect`) | 12〜151 | 応答の照合 (うらら型) |
| 強制効果 (`mandatory`)、発動時の効果処理 (`on_card_activation`)、応答の禁止 (`in_response_to`、`on_event`)、無効化されない (Protection) | 34〜840 | チェーンの判断 |
| 一時的な移動・コントロールの期限 (`until`、`at`、`control_until`)、`to_controller`、`alternatives`、`treated_as_summon`、`equip_to` | 46〜1,334 | 資源の判断 (カードが戻るか、どちらの場に出るか、どちらの処理を選べるか) |
| 召喚する処理の素材 (`material_from`、`material_includes`、`material_to`)、素材の取得元・限定、チューナー扱い | 14〜2,447 | 素材の判断 |
| 動詞 `pay_lp` / `declare` / `negate_attack` / `negate_summon` / `end_battle_phase` / `skip_phase` / `place_counter` / `remove_counter` | 31〜745 | 処理の種類 (検索の動詞) |
| 処理ごとの条件 (`Action.condition`)、数の比較 (`than`、`compare`)、否定 (`negate`) | 53〜95 | 発動・適用の条件 |
| 2つの数の比較の差 (`excess`)、前の処理の数 (`previous_count`) | 数十 | 枚数の上限 (資源の量) |

## 4. 決めていただきたいこと

1. **処理のメモ書き (`note`) の廃止** (規則4): 廃止すると、メモ書きで済ませていた記述が要レビューに出てきます。
   一時的に要レビューが増えますが、不足が見えるようになります。廃止してよいですか。
2. **出現枚数の基準 (規則3) を100枚とすること**: 全カードの棚卸しで、構造の概念の大半は100枚の前後で分かれます
   (例: `normal_summon_without_tribute` 70枚、`tribute_summon` 69枚はタグ、`extra_normal_summon` 74枚はルールの変更
   なので項目)。基準はこれでよいですか。
3. **`original_value` (元々の攻撃力など、786枚)**: 処理で「元々の攻撃力を〜にする」の細部はタグにします。一方で、
   「元々の攻撃力が1500以下のモンスター」のような対象の条件はフィルターの項目 (`filter_stat`) で持つべきなので、
   フィルターに「元々の」を表す項目を加えます。この分け方でよいですか。

## 5. 実装した内容 (IR v3)

1. 2節の項目をモデルから外し、タグ `Effect.annotations` (`pattern`, `span`) を加えた。戦闘中の時点のイベントは
   `battle_timing` にまとめた。処理の `note` は廃止した。対象の条件の「元々の」は `FStat.original` で持つ。
2. v2 の文書は読み込み時に変換する (`model.upgrade_document`): 外した項目は、その要素の範囲を持つタグにする。
   `note` は未対応の記述にする。効果の外 (召喚の手順、発動の許可) の細部は、タグを付ける場所がないので
   未対応の記述にする。保存済みの298枚はすべて v3 として読め、未対応の記述200件・タグ54件になった。
   評価ケースは 12/12 合格のまま。
3. 目録の版を 2 にし、タグの型に `tag` (タグの名前) を持たせた (28種類)。指示のタグの一覧が目録と一致することを
   テストで確かめる。
4. 検証: 目録にないタグ (`unknown_tag`)、動詞 `other` (`unsupported_verb_other`)、条件 `other`
   (`unsupported_condition_other`) を要レビューにする。
5. 検索: タグを持つ効果は、根拠に `undetermined_parts` (判定できない部分がある) を示す。評価の構成要素に
   `annotations` を加えた。
6. スキーマは約5%短くなった (54,231 → 51,354 文字)。指示は、外した説明の分をタグの一覧に置き換えたので、
   ほぼ同じ長さ (約21,000 文字)。

残りの作業: 影響範囲の再抽出 (T069)、上限額での実行 (T070)、見本 (T071)、抽出方法の比較 (T072)。

## 6. 追加の案 (T089、2026-11-27、未承認)

**根拠**: 《ビットロン》以降 6,030枚の抽出 (haiku) の未対応の記述 1,756件を、記述の内容で分類した (分類の規則は
キーワード。件数は目安)。枚数はこの範囲の値で、全カードでは2倍強になる見込み。

### 6.1 指示の修正で済むもの (承認不要、実施中)

既存のタグで表せるのに、haiku が未対応の記述にしていたもの。指示に「未対応にする前に確かめるタグ」を加え、
該当する348枚だけを再抽出する。

| 種類 | 件数 | 枚数 | 当てるタグ |
|---|---:|---:|---|
| 値の参照 (その攻撃力の半分、元々の数値、LP と同じ) | 226 | 219 | `quantity_detail` / `original_value` / `count_detail` |
| 時点・フェイズの細部 | 64 | 64 | `phase_moment` / `battle_timing_point` |
| 列・ゾーンの位置 | 32 | 30 | `zone_spot` |
| サイコロ・コイン | 27 | 23 | `random_game_mechanic` |
| 数との一致 (レベルが枚数と同じ) | 13 | 13 | `count_detail` |
| Pスケール | 11 | 11 | `pendulum_scale` |

融合の素材の取得元・条件 (93件・90枚) も、多くは既存の項目 (`material_from`、`material_includes`、
素材の取得元の `owner: opponent`) で表せる。指示の例を足して直す。

### 6.2 項目に加える案 (決めていただきたいこと)

検索・照合に効く (規則1) か、全カードで100枚以上の見込み (規則3) のもの。

| 案 | 件数 | 枚数 | 内容 | 効く判断 |
|---|---:|---:|---|---|
| A. 素材・リリースのレベルの合計 | 102 | 99 | 素材の組の条件に `level_sum` (召喚するモンスターのレベルと同じ / 以上) を加える。儀式召喚のリリースと、「レベルの合計が〜になるように」の素材 | 素材の判断 (儀式召喚に使えるか) |
| B. 離れた時の行き先 | 73 | 71 | 処理に `on_leave` (`banished` / `deck_bottom` / `hand` など) を加える。「この効果で特殊召喚したモンスターはフィールドから離れた場合に除外される」 | 資源の判断 (墓地に行かないので墓地の効果・蘇生に使えない) |
| C. イベントの種類の追加 | 86 | 85 | `set` (セットされた)、`targeted` (効果・攻撃の対象になった)、`equipped` (装備された)、`materials_detached` (X素材が全て取り除かれた)、`placed` (魔法・罠ゾーンに置かれた) | 照合 (何で誘発するか) |
| D. 条件の組み合わせ | 90 | 89 | 条件の種類 `any_of` (下位の条件のいずれか) を加える。「〜か、〜の場合」 | 発動・適用の条件 |
| E. イベントの細かい条件 | 82 | 82 | イベントに `direct_attack` (直接攻撃) と、相手側のカードの条件 `counterpart` (攻撃したモンスター、破壊したモンスター) を加える。原因 (`cause`) は既にあるので指示で直す | 照合 (誘発の条件) |
| F. 耐性の条件 | 62 | 61 | 耐性に `conditions` (〜が存在する限り、装備している間) を加える | チェーン・除去の判断 |
| G. 代わりの処理の条件 | 51 | 51 | 代わりの処理に `conditions` を加える | 資源の判断 |

### 6.3 タグに加える案

| 案 | 件数 | 枚数 | タグ |
|---|---:|---:|---|
| H. 選ぶカードの組の条件 (同名・異なる名前・同じレベル) | 31 | 31 | `selection_group` |
| I. 効果を無効にして特殊召喚する | 21 | 20 | `summon_negated` |

その他 (約600件) は、効果のコピー、対象の受け手 (X素材にする相手)、じゃんけんなど個別の細部で、1種類あたりは
数枚にとどまる。未対応の記述のまま (要レビュー) とする。

承認された案は、目録の型を加えたうえで `ir inventory --save` で型を含むカードを記録し、
`ir extract --reextract patterns --pattern ...` でその型を含むカードだけを再抽出する (T069 の仕組み)。
