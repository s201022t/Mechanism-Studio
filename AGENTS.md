# Development Rules — Mechanism Studio

## Status
2026-12-30: The owner instructed development to start (see `docs/CHANGELOG_REQUIREMENTS.md`). Implementation is in progress; `TASKS.md` lists what is done, not done and unverified. No design is approved for manufacturing.

## Core principles
1. User-visible simplicity: registered components + quantities + minimal constraints should be enough to request candidate designs.
2. The project is **engineering CAD**, not a visual toy. Every generated part must be traceable to data and constraints.
3. Never label a candidate **manufacturable**, **safe**, **mechanically valid**, or **verified** without a documented check and evidence.
4. Verification states: **PASS**, **FAIL**, **UNKNOWN**, **NOT_APPLICABLE**. Missing component data or unsupported geometry implies UNKNOWN; NEVER silently PASS.
5. Critical FAIL or UNKNOWN must block final manufacturing approval. Proposals may still be previewed explicitly as incomplete.
6. Avoid unrealistic examples or synthetic demonstrations in lieu of the real acceptance fixtures. A demo never establishes mechanical correctness.
7. Preserve precise source provenance, manufacturer, part number, revision, units, tolerances, and verification status for all part records.
8. No guessed hole patterns, board pinouts, voltages, servo angles/torques, encoder counts, or cable bend radii. Unknown remains unknown and must be requested or measured.
9. Symmetry is a preference unless explicitly configured as hard. Respect mechanical and connector constraints first.
10. A model's geometric body is NOT enough to infer an electrical or mechanical interface. Explicit metadata is required.
11. No paid external AI API as a required dependency. Local algorithms and open-source CAD engines are preferred, subject to evaluation.
12. Keep source, fixtures, tests, and documentation in this repository. Do not create unnecessary PRs/branches for a documentation review; follow owner instructions for branch workflow.
13. Changes require evidence: exact changed files, commands, test outcomes, limitations, and Git commit SHA. Never report tests run unless actually executed.
14. Do not modify unrelated files, add dependencies without documenting license constraints, or commit binaries/secrets.
15. Do not force push. Do not remove user content. Preserve an explicit requirements change log.

## Development gates
- Gate 0: requirements review approved by owner.
- Gate 1: documented CAD kernel POC with numeric dimension tests, STEP/STL round-trip, repeatability and licensing check.
- Gate 2: real-part library and baseline base design with mounting/clearance evidence.
- Gate 3: wiring and moving mechanism verification.
- Gate 4: manufacturing validation with real prints and assembly results.
A gate's criteria cannot be relaxed simply to report progress.

## Review and testing
Read `docs/REQUIREMENTS.md`, `docs/COMPONENT_SCHEMA.md`, `docs/ACCEPTANCE_TESTS.md`, and `docs/OPEN_QUESTIONS.md` before implementation. For every functionality claim include reproducible geometry, parameters, component revision, checks performed, and UNKNOWNs.

## Status reports
Report in Japanese. Distinguish completed implementation from proposal; state blockers without inventing values. A render or screenshot is not verification.

## Latest owner decisions
Read docs/USER_DECISIONS.md first; it supersedes conflicting draft requirements. Electrical validation and wiring visualization are out of scope. Use physical cable clearance only. START_CLAUDE.md defines the execution workflow after owner approval. Preserve all reference CAD files.

## 2026-12-31 owner review (highest priority for T00)
Read `docs/T00-4_DESIGN_QUALITY.md` and `docs/T00-4_OWNER_ANSWERS.md` before continuing. Do not mark T00 complete based on tests alone.

## 最新寸法正本
`docs/COMPONENT_DIMENSION_REGISTER.md` を最優先で読み、旧寸法記録と矛盾する場合は本書を優先。既提供値の再質問禁止。質問待ちで停止しない。

## T00-5 最新改修指示
`docs/T00-5_PERFORMANCE_AND_QUALITY.md` を読み、テスト高速化を先行してT00-4の残課題を継続する。検査精度・実機承認基準は維持。


## T00-6 最新優先指示
`docs/T00-6_CHASSIS_REDESIGN.md` と `docs/T00-6_NEXT_PROMPT.md` を最優先で実行。参考資料索引は `references/robots/REFERENCE_INDEX.md`。T00-5性能目標と既存検証基準を維持。

## T00-7 最新優先指示
`docs/T00-7_WRO_PRACTICAL_REDESIGN.md` と `docs/T00-7_NEXT_PROMPT.md` を最優先で実行。旧配置制約・寸法既定値と矛盾する場合はT00-7を優先。既存検証基準は維持。

## T00-7 追加指示(2027-01-02)
`docs/T00-7_ADDENDUM_2027-01-02.md` を読み、他のT00-7文書と矛盾する場合はこれを優先する。


## T00-8 所有者最新指示（2027-01-02）
`docs/T00-8_BASE_REDESIGN.md`、`docs/T00-8_RESEARCH.md`、`docs/T00-8_NEXT_PROMPT.md` を最優先。MOTION基板面は地面と平行(HARD)、縦置き・傾斜禁止。ベース品質に集中し、新規アーム開発は後回し。旧T00-7の矛盾する配置許可を上書き。既存回帰・実機承認基準は維持。


## T00-8 厳格化（最新・最優先）
`docs/T00-8_QUALITY_FIRST.md` を最優先で実行。既存方式の再構築を許容し、原因分析・方式比較・独立品質ゲート・反復検証を必須とする。12時間は予算であり完成基準ではない。
