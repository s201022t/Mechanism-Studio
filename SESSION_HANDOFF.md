# 作業の引き継ぎ(2026-12-31)

中断や上限のあとは、この順に読めば再開できます: この文書 → [TASKS.md](TASKS.md) → [TEST_RESULTS.md](TEST_RESULTS.md) → [AGENTS.md](AGENTS.md)。

## 現在地
不在時の指示([docs/T00_AUTONOMOUS_INSTRUCTIONS.md](docs/T00_AUTONOMOUS_INSTRUCTIONS.md))に沿った作業。実装、代表モデル12件、全テスト(108件合格)、配布版の確認、記録まで完了。残りは TASKS.md の制限と、実測・実機が必要な項目。

## コードの地図
| 場所 | 内容 |
|---|---|
| `mechstudio/design/` | `base.py`(ベース)、`arm.py`・`mount.py`・`stage.py`・`link.py`(アーム)、`wiring.py`・`clips.py`(配線と固定柱)、`search.py`(評価と出力)、`manual.py`(組立手順) |
| `mechstudio/verify/` | 生成とは独立した検査 |
| `mechstudio/jobs/` | `runner.py`(探索)、`improve.py`(精度向上)、`worker.py`(画面からの別プロセス) |
| `mechstudio/app/` | ローカルHTTPサーバと画面(three.js) |
| `mechstudio/library/`, `components/` | 部品と根拠 |
| `tools/` | `build_dist.py`(配布)、`make_representatives.py`(代表モデル12件) |

## よく使うコマンド
```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest
```
```powershell
.\.venv\Scripts\python.exe -X utf8 tools\make_representatives.py
```
```powershell
.\.venv\Scripts\python.exe -X utf8 tools\build_dist.py --zip
```

全テストは約15分、代表モデルは約30分(i5-4670)。

## 注意
- 出力(STEP/STL/3MF/画像/配布zip)は `out/`、`dist/` にあり、Gitには入れない。
- 精度向上の実行中に `mechstudio/` を書き換えない(途中で起動するワーカーが新しいコードを読む)。
- 探索の省略(`skipped`)は順位の下限だけに基づく。順位の基準を変えたら `search.cannot_beat` と `base.generate(plan_only=True)` を合わせる。
- 参照CAD(`references/models`)は変更しない。GitHub Releaseの公開はしない(所有者の許可が必要)。
- 最新コミットは `git log -1`。

## 次の作業の候補
1. 配線の固定: 部品の上を通る区間の固定方法(上段デッキに柱を立てる、結束穴)。
2. アームの可動部と配線の引っ掛かり検査。
3. 別PCとGTX 970での確認、実機の印刷(docs/HARDWARE_CHECK.md)。
