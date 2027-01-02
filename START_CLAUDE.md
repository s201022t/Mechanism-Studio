# Claude Code 開発開始指示
所有者から開始指示を受けたら AGENTS.md、docs/USER_DECISIONS.md、INITIAL_COMPONENTS.md、UI_UX.md、REQUIREMENTS.md、DESIGN_ENGINE.md、COMPONENT_SCHEMA.md、ACCEPTANCE_TESTS.md、ROADMAP.md、OPTIMIZATION_PLAN.md を読む。最新確認済み要件を優先。
1. 現在のリポジトリを確認し、既存ファイルを保持。固定絶対パス禁止。
2. CADカーネルとWindows配布方式を実測・ライセンス比較し選定。STEP往復、穴寸法、簡易表示、UI応答を検証。
3. 参考STEP11点を解析し、意味の推測を確定扱いしない。部品データの出典を収集し不足はUNKNOWN。
4. 実部品ベース→物理配線・拡張→アーム→統合→分割→Research→配布の順に実装。独立検証は最初から実装。合成デモを実部品テストの代替にしない。
5. 各段階で実行可能なテスト、実CAD出力、失敗例、性能測定を保存。未実施テストをPASSにしない。
6. 通常の技術判断は自律的に進め、不可逆操作や要件変更・有料サービスのみ確認。途中状態と次タスクを記録。不要なPR/ブランチを作らず、所有者の指示に従いコミット・push。force push禁止。
7. TASKS.md と TEST_RESULTS.md を更新し、実装済み/未実装/未検証を区別。物理印刷・組立は所有者の実機確認が必要。

## 現在の優先作業
初期構築をやり直すのではなく、docs/COMPONENT_DIMENSION_REGISTER.md と docs/T00-4_DESIGN_QUALITY.md の最新指示を実行する。旧測定依頼は正本で置換し、提供済み寸法の再質問禁止。実機評価証跡を準備し、通常作業は自律実行。


## T00-6 最新優先指示
`docs/T00-6_CHASSIS_REDESIGN.md` と `docs/T00-6_NEXT_PROMPT.md` を最優先で実行。参考資料索引は `references/robots/REFERENCE_INDEX.md`。T00-5性能目標と既存検証基準を維持。

## T00-7 最新優先指示
`docs/T00-7_WRO_PRACTICAL_REDESIGN.md` と `docs/T00-7_NEXT_PROMPT.md` を最優先で実行。旧配置制約・寸法既定値と矛盾する場合はT00-7を優先。既存検証基準は維持。


## T00-8 所有者最新指示（2027-01-02）
`docs/T00-8_BASE_REDESIGN.md`、`docs/T00-8_RESEARCH.md`、`docs/T00-8_NEXT_PROMPT.md` を最優先。MOTION基板面は地面と平行(HARD)、縦置き・傾斜禁止。ベース品質に集中し、新規アーム開発は後回し。旧T00-7の矛盾する配置許可を上書き。既存回帰・実機承認基準は維持。


## T00-8 厳格化（最新・最優先）
`docs/T00-8_QUALITY_FIRST.md` を最優先で実行。既存方式の再構築を許容し、原因分析・方式比較・独立品質ゲート・反復検証を必須とする。12時間は予算であり完成基準ではない。
