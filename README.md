# Mechanism Studio

ロボット向けの **部品選択型・自動設計CAD**（要件レビュー中）。

登録済みのモータ、タイヤ、制御基板、センサ、アクチュエータ、機構部品を選び、個数と最低限の制約を指定するだけで、製造・組立・配線・動作条件を検証できる設計候補を生成することを目標とします。

> **現状(2026-12-31):** 独立2輪ベース、アーム機構(ラック・スライダー・グリッパー・昇降リンク・掴んで持ち上げるグリッパー)、両者の同時設計、形状検査、STEP/STL・部品表の出力が動く開発版です。
> 実部品の寸法に未確定のものがあるため、**どの設計もまだ製造承認できません**。実機印刷・組立は未実施です。
> 実装済み/未実装は [TASKS.md](TASKS.md)、試験結果は [TEST_RESULTS.md](TEST_RESULTS.md)、再開の手順は [SESSION_HANDOFF.md](SESSION_HANDOFF.md) を参照してください。
実機で確かめる手順は [docs/HARDWARE_CHECK.md](docs/HARDWARE_CHECK.md)、測ってほしい寸法は [docs/MEASUREMENTS_NEEDED.md](docs/MEASUREMENTS_NEEDED.md)。

## 使い方(Windows / Python 3.12)

```powershell
.\start.ps1
```

ブラウザで `http://127.0.0.1:8765/` が開きます。対象を選んで「開始」を押すと探索が進み、候補と問題点が表示されます。
画面を使わない場合:

```powershell
.\.venv\Scripts\python.exe -X utf8 -m mechstudio design examples\wro_two_wheel.json --out out\wro
```

出力には STEP、STL、3MF、部品表、組立手順が含まれます。画面の「部品ライブラリ」で部品の追加・編集・STEP取込、「精度向上」で放置型の設計規則の改善ができます。

別のWindows PCで使う配布フォルダ(Python不要、約210 MB)は次で作れます。`dist\MechanismStudio.zip` を展開して `start.cmd` を実行します。

```powershell
.\.venv\Scripts\python.exe -X utf8 tools\build_dist.py --zip
```

テスト:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

```powershell
.\.venv\Scripts\python.exe -m pytest
```

## 要件レビューの入口

1. [機能一覧と概要](docs/FEATURES.md) — 機能ID、概要、優先度
2. [要件定義書](docs/REQUIREMENTS.md) — 入力、制約、ユーザーフロー、非機能
3. [部品登録スキーマ](docs/COMPONENT_SCHEMA.md) — モータ・MOTION・センサ・サーボ・配線・取付け
4. [設計エンジン](docs/DESIGN_ENGINE.md) — 候補生成、配線、分割、機構互換性
5. [検証・受入基準](docs/ACCEPTANCE_TESTS.md) — 実部品と失敗ケース
6. [段階的開発計画](docs/ROADMAP.md) — 各フェーズの完了条件
7. [未決定事項](docs/OPEN_QUESTIONS.md) — 要確認の仕様
8. [開発エージェント運用](AGENTS.md) — 根拠のない成功報告を防ぐルール

## 想定利用方法

部品ライブラリ登録 → 使用する部品と数量の選択 → 最大外形やストロークなどの最小条件入力 → 配置・ベース・アーム・配線・製造向け分割を探索 → 合格候補と未検証項目を表示 → 必要に応じ調整 → STEP/STL等へ出力。

## スコープ

- Windowsデスクトップでの利用を第一候補とし、外部の生成AI APIへの従量課金を必須にしません。
- CAD形状演算は Open CASCADE を採用しました([技術選定](docs/TECH_SELECTION.md))。
- 初期検証は実際のWRO向け独立2輪ロボットで行いますが、将来的に他のロボットへ拡張できる設計にします。

## 開発ステータス

所有者の開始指示(2026-12-30)により実装中です。[要件変更ログ](docs/CHANGELOG_REQUIREMENTS.md)、[技術選定](docs/TECH_SELECTION.md)、[参照CAD解析](docs/REFERENCE_ANALYSIS.md)。

## Repository

https://github.com/s201022t/Mechanism-Studio

## 最新の開発入口
[確認済み要件](docs/USER_DECISIONS.md)（旧草案より優先）、[初期部品](docs/INITIAL_COMPONENTS.md)、[UI/UX](docs/UI_UX.md)、[精度向上](docs/OPTIMIZATION_PLAN.md)、[Claude Code開始指示](START_CLAUDE.md)、[参考CAD](references/models/)。
