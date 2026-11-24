# Specification Quality Checklist: カード効果の構造化表現 (Effect IR)

**Purpose**: Validate specification completeness and quality before proceeding to planning
**Created**: 2026-11-23
**Feature**: [spec.md](../spec.md)

## Content Quality

- [x] No implementation details (languages, frameworks, APIs)
- [x] Focused on user value and business needs
- [x] Written for non-technical stakeholders
- [x] All mandatory sections completed

## Requirement Completeness

- [x] No [NEEDS CLARIFICATION] markers remain
- [x] Requirements are testable and unambiguous
- [x] Success criteria are measurable
- [x] Success criteria are technology-agnostic (no implementation details)
- [x] All acceptance scenarios are defined
- [x] Edge cases are identified
- [x] Scope is clearly bounded
- [x] Dependencies and assumptions identified

## Feature Readiness

- [x] All functional requirements have clear acceptance criteria
- [x] User scenarios cover primary flows
- [x] Feature meets measurable outcomes defined in Success Criteria
- [x] No implementation details leak into specification

## Notes

- 要確認事項3件はユーザーの回答で解決済み (2026-11-23): 抽出は `claude -p` を用いる / 正解データは文字位置のみでリポジトリ管理 / 汎用カードは AI 案を運用者が確定。spec の Clarifications 節に記録。
- 抽出手段が `claude -p` になったため、FR-007・SC-007 を費用ではなく呼び出し回数・所要時間で表し、利用枠による中断と再開 (FR-008, SC-008) を追加した。
- 「PostgreSQL」「LLM」「content_hash」など入力に含まれた技術用語は、仕様本文では「ローカルDB」「言語モデル」「テキストの識別値」と抽象化した。言語モデルによる構造化 (FR-020) はユーザーが明示した方針のため要件として残している。
- 評価ケースのカード名は、受け入れ条件を具体的に検証するためのテストデータとして記載している。
