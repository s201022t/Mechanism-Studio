# 作業の引き継ぎ(2026-12-31)

中断や上限のあとは、この順に読めば再開できます: この文書 → [TASKS.md](TASKS.md) → [TEST_RESULTS.md](TEST_RESULTS.md) → [AGENTS.md](AGENTS.md)。

## 現在地
T00-4のソフトウェア側の改修を2巡実施(コミット済み)。2巡目は爪を対象物(箱・円柱)に合わせる改修と、上段・板端への配線固定部。結果は TEST_RESULTS.md の「改修前後の比較」、残りは TASKS.md の「T00-4」の表。代表モデル15件は `out/representative/`(zipは `dist/representative_models.zip`)、改修前は `out/baseline_t004/`。実機確認(H01〜H15)は全項目が未実施。

## コードの地図
| 場所 | 内容 |
|---|---|
| `mechstudio/design/` | `base.py`(ベース)、`arm.py`・`mount.py`・`stage.py`・`link.py`(アーム)、`wiring.py`・`clips.py`(配線と固定柱)、`search.py`(評価と出力)、`manual.py`(組立手順) |
| `mechstudio/verify/` | 生成とは独立した検査 |
| `mechstudio/jobs/` | `runner.py`(探索)、`improve.py`(精度向上)、`worker.py`(画面からの別プロセス) |
| `mechstudio/app/` | ローカルHTTPサーバと画面(three.js) |
| `mechstudio/library/`, `components/` | 部品と根拠 |
| `tools/` | `build_dist.py`(配布)、`make_representatives.py`(代表モデル15件) |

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

全テストは約20分、代表モデルは約20分(i5-4670)。

## 注意
- 出力(STEP/STL/3MF/画像/配布zip)は `out/`、`dist/` にあり、Gitには入れない。
- 精度向上の実行中に `mechstudio/` を書き換えない(途中で起動するワーカーが新しいコードを読む)。
- 探索の省略(`skipped`)は順位の下限だけに基づく。順位の基準を変えたら `search.cannot_beat` と `base.generate(plan_only=True)` を合わせる。
- 参照CAD(`references/models`)は変更しない。GitHub Releaseの公開はしない(所有者の許可が必要)。
- 最新コミットは `git log -1`。

## 次の作業の候補
1. 昇降の荷の保持部品(対象を拾う高さの決定が必要)、リンク形状、運搬・戻し姿勢の検査。
2. 80 mmを超える配線区間の支持(部品の上を渡る固定部、結束穴)。
3. 単体グリッパーの画面に対象物の入力欄を足す。
4. 開始/展開姿勢の表示、実スライサー確認、実機評価(docs/HARDWARE_CHECK.md)。
