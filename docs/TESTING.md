# テストの実行方法(Windows / PowerShell)

追加の依存はありません(`pytest` と標準ライブラリのみ)。作業フォルダはリポジトリの直下です。

| 段階 | 内容 | 目標 | コマンド |
|---|---|---|---|
| smoke | カーネルと部品ライブラリ | 10秒 | `.\.venv\Scripts\python.exe -X utf8 tools\run_tests.py smoke` |
| unit | ロボット全体を生成しないテスト | 30秒 | `.\.venv\Scripts\python.exe -X utf8 tools\run_tests.py unit` |
| affected | `origin/main` との差分が影響するテスト | 1〜2分 | `.\.venv\Scripts\python.exe -X utf8 tools\run_tests.py affected` |
| full | 収集した全テスト(push前に必須) | 5分、最大10分 | `.\.venv\Scripts\python.exe -X utf8 tools\run_tests.py full` |
| release | full と代表モデル15件 | - | `.\.venv\Scripts\python.exe -X utf8 tools\run_tests.py release` |

目標は暫定です。2026-12-31の実測は smoke 8秒、unit 8秒、full 596秒(133件)、代表モデル15件の生成1465秒。実測値は [TEST_RESULTS.md](../TEST_RESULTS.md) にあります。

## 差分の選び方
`affected` は変更したファイルから選びます。`cad` `core` `design` `verify` `components` `library/store.py` `jobs/runner.py` など、対応表(`tools/run_tests.py` の `AFFECTS`)にないファイルが1つでも変われば全テストになります。文書だけの変更では何も実行しません。

## 並列実行
テストファイルごとに別プロセスで実行し、前回25秒以上かかったテストは単独で実行します。長いものから始めます。内部でワーカーを起動するテストは、その数だけ枠を使います。`--jobs N` で同時数を変えます(既定は4。このPCでは1→4でほぼ比例して速くなりました。画面の設計ジョブの既定は3のままです)。
全件が実行されたことは「選んだ件数」と「合格した件数」の一致で確認し、一致しなければ失敗にします。

所要時間の初期値は `tests/durations.json`、直近の値は `out/perf/durations.json` です。

## 測定
```powershell
.\.venv\Scripts\python.exe -X utf8 tools\measure.py out\perf\full.json -- .\.venv\Scripts\python.exe -X utf8 tools\run_tests.py full
```
経過時間、全プロセスのCPU時間、確保メモリのピークを記録します。

```powershell
.\.venv\Scripts\python.exe -X utf8 tools\profile_design.py wro_with_gripper
```
1設計の時間を、CADの操作と設計の段階ごとに表示します。

## 高速化が結果を変えていないことの確認
変更前に指紋を保存し、変更後に比べます。全検査の判定と測定値、印刷部品の体積と外形、固定柱、配線長を比較します。
```powershell
.\.venv\Scripts\python.exe -X utf8 tools\fingerprint.py out\perf\fp_before.json
```
```powershell
.\.venv\Scripts\python.exe -X utf8 tools\fingerprint.py out\perf\fp_after.json --compare out\perf\fp_before.json
```

## 全配置の比較
ある例の全配置を生成して検査し、変更前の結果と比べます。不合格なしの配置が失われると終了コード1になります。テストではないので、設計の形を変えたときに使います。
```powershell
.\.venv\Scripts\python.exe -X utf8 tools\sweep_layouts.py wro_two_wheel out\sweep\after.json --jobs 3 --compare out\sweep\before.json
```

## スライサーでの確認
インストール済みの Bambu Studio で、フォルダ内の STL を1点ずつ A1 mini の設定でスライスし、成否・重量・時間・サポート・警告を記録します。印刷して確認した結果ではありません。
```powershell
.\.venv\Scripts\python.exe -X utf8 tools\slice_check.py out\representative\base_compact --out out\slicer\compact.json
```

## 測定の注意
このPC(i5-4670、4コア、RAM 7.9 GB)は他のアプリと共用で、空きメモリが少ないと経過時間が大きく揺れます。比較にはCPU時間も使ってください。
