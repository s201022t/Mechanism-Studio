# 作業の引き継ぎ(2027-01-03)

中断や上限のあとは、この順に読めば再開できます: この文書 → [TASKS.md](TASKS.md) → [TEST_RESULTS.md](TEST_RESULTS.md) → [AGENTS.md](AGENTS.md)。

## 最新: T00-8(2027-01-02、ベース再設計。ここから読む)
指示は `docs/T00-8_QUALITY_FIRST.md` と `docs/T00-8_BASE_REDESIGN.md`。記録は [reports/t00-8](reports/t00-8/README.md)。**実機未検証のため完成ではありません。**

- 制御基板は地面と平行(HARD)。立てる配置は生成・検査・旧ジョブ表示のすべてで使いません。その結果、T00-7のアーム一体の骨格(216 mm)は取り下げ、アーム付きは板の配置です。
- 採用案(キャスター2個): 197×113.7×69.6 mm、5点、73.1 cm³。電池は前方で床に直置き、M3の頭で止める。天板は固定点を結ぶ部材、床は格子。
- 2027-01-03: 床の肋を4 mmに、電池後方のくぼみを45°の受け面に、配線の引き直し失敗の記録を修正。全193テストと代表17件は不合格なし。
- 残り(優先順): (1) 印刷と実測([HARDWARE_CHECK](docs/HARDWARE_CHECK.md))、(2) 新しい形の骨格の追加と配置の連続最適化、(3) 小基板の固定方法、(4) 探索時間(目標30秒に未達)、(5) `print_support` に橋渡しの長さを入れる。電池を中央に立てる案の干渉は、直しても採用案より長いので保留。
- 探索やテストの実行中は `mechstudio/` を編集しない(子プロセスが読み込むため)。

## 現在地
2027-01-02: 配置の自由化(基板と電池の位置を独立に探索)、端子と固定穴の連動、アーム一体の中央積層、荷を含む安定性、経路探索の高速化まで。指示は `docs/T00-7_ADDENDUM_2027-01-02.md`(不在中の進め方を含む)。汎用性検証・代表モデル再測定まで実施(全186テスト合格)。次の候補: (1)グリッパー型アーム用の2本足の床板、(2)小型ベース探索の高速化(順位の下限に安定性を使う)、(3)端子と質量の実測値の反映、(4)参考機の構造の追加解析、(5)小基板の側面積層。以下は過去の記録。

T00-4のソフトウェア側の改修を2巡実施(コミット済み)。2巡目は爪を対象物(箱・円柱)に合わせる改修と、上段・板端への配線固定部。結果は TEST_RESULTS.md の「改修前後の比較」、残りは TASKS.md の「T00-4」の表。代表モデル17件は `out/representative/`(zipは `dist/representative_models.zip`)、改修前は `out/baseline_t004/`。実機確認(H01〜H15)は全項目が未実施。

T00-5: テストを高速化した(全テスト3500秒→596秒)。主因は配線固定部の配置だった。`design/clips.py` を変えるときは `tools/fingerprint.py` と `tools/profile_design.py` で確認する。昇降には指定した対象物の受け皿が付く。

T00-6: 板をフレーム構造にした(`design/frame.py`)。体積は標準ベースで34%減、予測重量21%減、外形は同じ。次は指示の項目3(アームの取得〜解放)と4(ベースとの同時最適化)で、どちらも未着手。全テストは761秒だったので、他のアプリを閉じた状態で再測定する。T00-7: 掴んで持ち上げる `pick` アームを追加(`design/pick.py`)。STL・3MFは印刷向きに回して出力。次の候補は、pickの探索時間の短縮(代表ケースで約22分)、アームと電装を重ねた全長短縮、昇降サーボ線の固定。

T00-8: baseの板が裏のネジ座で浮いて印刷される不具合を修正(`caster_spacer`、継ぎ目の座は上面)。印刷の確認は `tools/slice_check.py --support` も使うこと(サポートなしの成功は印刷できる証拠にならない)。

T00-9: アーム付きの探索を高速化(下限にアームの張り出しを追加)。pickは約22分→約4.5分。下限の確認は、生成済みの `job.json` の各配置で `search.plan` の `length` が実寸以下であること。

T00-10: アーム搭載時に `sensors: inner`(ラインセンサを小基板の下、キャスターをその先)の配置を追加し、全長を22〜31 mm短縮。候補の配置数が増えた。

設計の形を変えたら `tools/sweep_layouts.py`、印刷の確認は `tools/slice_check.py`。

指示書のT00-6(骨格再設計): 中央積層の骨格 `design/stack.py` を追加(箱型・横梁)。`request.architecture` は plate / stack / auto。評価は `jobs/ratings.py`、保存先は `user_ratings/`(Gitに入れない)。比較は `reports/t00-6/`(`tools/compare_views.py`)。**次はアーム一体の骨格**(現状アーム付きは板の配置)。試した版は、コントローラの前にアームを置くと全長が25〜40 mm伸びたので、側枠にアーム台を渡すなど置き方から見直す。ほかに体積78→75 cm³、配線の固定部、所有者の評価の反映。

T00-7(指示 `docs/T00-7_WRO_PRACTICAL_REDESIGN.md`)実施中: モータ56.5mm、中央積層は電池をモータ後ろへ横置き+隔壁(`design/stack.py`)、キャスター1〜6、質量の幅による重心・支持・転倒余裕(`design/stability.py`)。棄却ルール一覧(`docs/REJECTION_RULES.md`)、寸法図(`app/static/dimensions.js`)、前後比較(`reports/t00-7/`)まで実施。残り: アーム一体の骨格、側面積層(縦置き基板)と電池の前方配置、横梁型の配線と隔壁の干渉、キャスター2個の中央積層の安定(後ろ中央が後方電池の道に当たる)、参考機の構造の追加反映、性能。探索の再実行は空の出力先で行う(同じ先だと前回の「省いた」結果を引き継ぐ)。

## コードの地図
| 場所 | 内容 |
|---|---|
| `mechstudio/design/` | `base.py`(ベース)、`arm.py`・`mount.py`・`stage.py`・`link.py`(アーム)、`wiring.py`・`clips.py`(配線と固定柱)、`search.py`(評価と出力)、`manual.py`(組立手順) |
| `mechstudio/verify/` | 生成とは独立した検査 |
| `mechstudio/jobs/` | `runner.py`(探索)、`improve.py`(精度向上)、`worker.py`(画面からの別プロセス) |
| `mechstudio/app/` | ローカルHTTPサーバと画面(three.js) |
| `mechstudio/library/`, `components/` | 部品と根拠 |
| `tools/` | `build_dist.py`(配布)、`make_representatives.py`(代表モデル17件)、`sweep_layouts.py`(全配置の比較)、`slice_check.py`(スライス確認) |

## よく使うコマンド
テストは [docs/TESTING.md](docs/TESTING.md)。
```powershell
.\.venv\Scripts\python.exe -X utf8 tools\run_tests.py full
```
```powershell
.\.venv\Scripts\python.exe -X utf8 tools\make_representatives.py
```
```powershell
.\.venv\Scripts\python.exe -X utf8 tools\build_dist.py --zip
```

## 注意
- 出力(STEP/STL/3MF/画像/配布zip)は `out/`、`dist/` にあり、Gitには入れない。
- 精度向上の実行中に `mechstudio/` を書き換えない(途中で起動するワーカーが新しいコードを読む)。
- 探索の省略(`skipped`)は順位の下限だけに基づく。順位の基準を変えたら `search.cannot_beat` と `base.generate(plan_only=True)` を合わせる。
- 参照CAD(`references/models`)は変更しない。GitHub Releaseの公開はしない(所有者の許可が必要)。
- 最新コミットは `git log -1`。

## 次の作業の候補
1. 80 mmを超える配線区間の支持(部品の上を渡る固定部、結束穴)と経路の短縮。
2. 昇降で床から拾う方式(対象物の形状が決まってから)、取得高さと解放姿勢、掃引の連続確認。
3. ベース・アーム・配線の同時最適化、参照STEPとの再比較。
4. テスト5分目標: 生成の残りはブーリアンが大半。テスト間で同じ設計を共有する案。
5. 開始/展開姿勢の表示、実スライサー確認、実機評価(docs/HARDWARE_CHECK.md)。
