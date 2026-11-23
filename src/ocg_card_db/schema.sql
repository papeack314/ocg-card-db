-- Normalized schema for searching cards the same way as the official database.
-- Master IDs equal the official search form values (ctype/attr/species/other/effe/linkbtn).
-- Keep master values in sync with src/ocg_card_db/masters.py.
-- This script is idempotent and runs at the start of every fetch.

-- ---------- Masters ----------
CREATE TABLE IF NOT EXISTS card_types (
    id   smallint PRIMARY KEY,
    name text NOT NULL UNIQUE
);
INSERT INTO card_types (id, name) VALUES
    (1, 'モンスター'), (2, '魔法'), (3, '罠')
ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS attributes (
    id   smallint PRIMARY KEY,
    name text NOT NULL UNIQUE
);
INSERT INTO attributes (id, name) VALUES
    (11, '光属性'), (12, '闇属性'), (13, '水属性'), (14, '炎属性'),
    (15, '地属性'), (16, '風属性'), (17, '神属性')
ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS species (
    id   smallint PRIMARY KEY,
    name text NOT NULL UNIQUE
);
INSERT INTO species (id, name) VALUES
    (1, 'ドラゴン族'), (2, 'アンデット族'), (3, '悪魔族'), (4, '炎族'),
    (5, '海竜族'), (6, '岩石族'), (7, '機械族'), (8, '魚族'),
    (9, '恐竜族'), (10, '昆虫族'), (11, '獣族'), (12, '獣戦士族'),
    (13, '植物族'), (14, '水族'), (15, '戦士族'), (16, '鳥獣族'),
    (17, '天使族'), (18, '魔法使い族'), (19, '雷族'), (20, '爬虫類族'),
    (21, 'サイキック族'), (22, '幻神獣族'), (23, '創造神族'),
    (26, '幻竜族'), (27, 'サイバース族'), (34, '幻想魔族')
ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS monster_types (
    id   smallint PRIMARY KEY,
    name text NOT NULL UNIQUE
);
INSERT INTO monster_types (id, name) VALUES
    (0, '通常'), (1, '効果'), (2, '融合'), (3, '儀式'), (4, 'トゥーン'),
    (5, 'スピリット'), (6, 'ユニオン'), (7, 'デュアル'), (8, 'チューナー'),
    (9, 'シンクロ'), (10, 'エクシーズ'), (14, 'リバース'),
    (15, 'ペンデュラム'), (16, '特殊召喚'), (17, 'リンク')
ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS spell_trap_effects (
    id   smallint PRIMARY KEY,
    name text NOT NULL UNIQUE
);
INSERT INTO spell_trap_effects (id, name) VALUES
    (20, '通常'), (21, 'カウンター'), (22, 'フィールド'), (23, '装備'),
    (24, '永続'), (25, '速攻'), (26, '儀式')
ON CONFLICT DO NOTHING;

-- IDs follow the numeric keypad layout (official "linkbtn").
CREATE TABLE IF NOT EXISTS link_directions (
    id   smallint PRIMARY KEY,
    name text NOT NULL UNIQUE
);
INSERT INTO link_directions (id, name) VALUES
    (1, '左下'), (2, '下'), (3, '右下'), (4, '左'),
    (6, '右'), (7, '左上'), (8, '上'), (9, '右上')
ON CONFLICT DO NOTHING;

-- ---------- Cards ----------
CREATE TABLE IF NOT EXISTS cards (
    cid                  integer PRIMARY KEY,
    name                 text NOT NULL,
    ruby                 text,
    card_type_id         smallint NOT NULL REFERENCES card_types (id),
    text                 text,
    spell_trap_effect_id smallint REFERENCES spell_trap_effects (id),
    content_hash         char(64) NOT NULL,
    first_fetched_at     timestamptz NOT NULL DEFAULT now(),
    updated_at           timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT cards_spell_trap_effect_only_for_spell_trap
        CHECK ((card_type_id = 1) = (spell_trap_effect_id IS NULL))
);
CREATE INDEX IF NOT EXISTS cards_card_type_id_idx ON cards (card_type_id);
CREATE INDEX IF NOT EXISTS cards_spell_trap_effect_id_idx ON cards (spell_trap_effect_id);
CREATE INDEX IF NOT EXISTS cards_name_prefix_idx ON cards (name text_pattern_ops);

CREATE TABLE IF NOT EXISTS monsters (
    cid            integer PRIMARY KEY REFERENCES cards (cid) ON DELETE CASCADE,
    attribute_id   smallint NOT NULL REFERENCES attributes (id),
    species_id     smallint NOT NULL REFERENCES species (id),
    level          smallint,
    rank           smallint,
    link           smallint,
    atk            integer,
    def            integer,
    atk_raw        text,
    def_raw        text,
    pendulum_scale smallint,
    pendulum_text  text,
    CONSTRAINT monsters_one_of_level_rank_link
        CHECK (num_nonnulls(level, rank, link) = 1),
    CONSTRAINT monsters_link_has_no_def
        CHECK (link IS NULL OR (def IS NULL AND def_raw IS NULL)),
    CONSTRAINT monsters_atk_null_only_when_unknown
        CHECK (atk IS NOT NULL OR atk_raw = '?'),
    CONSTRAINT monsters_def_null_only_when_unknown_or_link
        CHECK (def IS NOT NULL OR link IS NOT NULL OR def_raw = '?')
);
CREATE INDEX IF NOT EXISTS monsters_attribute_id_idx ON monsters (attribute_id);
CREATE INDEX IF NOT EXISTS monsters_species_id_idx ON monsters (species_id);
CREATE INDEX IF NOT EXISTS monsters_level_idx ON monsters (level);
CREATE INDEX IF NOT EXISTS monsters_rank_idx ON monsters (rank);
CREATE INDEX IF NOT EXISTS monsters_link_idx ON monsters (link);
CREATE INDEX IF NOT EXISTS monsters_atk_idx ON monsters (atk);
CREATE INDEX IF NOT EXISTS monsters_def_idx ON monsters (def);
CREATE INDEX IF NOT EXISTS monsters_pendulum_scale_idx ON monsters (pendulum_scale);

CREATE TABLE IF NOT EXISTS card_monster_types (
    cid             integer NOT NULL REFERENCES cards (cid) ON DELETE CASCADE,
    monster_type_id smallint NOT NULL REFERENCES monster_types (id),
    PRIMARY KEY (cid, monster_type_id)
);
CREATE INDEX IF NOT EXISTS card_monster_types_type_idx ON card_monster_types (monster_type_id);

CREATE TABLE IF NOT EXISTS card_link_markers (
    cid          integer NOT NULL REFERENCES cards (cid) ON DELETE CASCADE,
    direction_id smallint NOT NULL REFERENCES link_directions (id),
    PRIMARY KEY (cid, direction_id)
);
CREATE INDEX IF NOT EXISTS card_link_markers_direction_idx ON card_link_markers (direction_id);
