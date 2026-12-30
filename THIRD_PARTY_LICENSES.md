# 第三者ソフトウェア

| 名称 | 版 | ライセンス | 同梱 |
|---|---|---|---|
| Open CASCADE Technology(`cadquery-ocp-novtk` 経由) | 8.0.1.2.0 | LGPL-2.1-only + OCCT例外 / バインディングは Apache-2.0 | いいえ(pipで取得) |
| three.js(`three.module.min.js`, `three.core.min.js`, `OrbitControls.js`) | 0.180.0 | MIT([全文](mechstudio/app/static/vendor/three.LICENSE)) | はい |
| pytest(開発時のみ) | 9.2.0 | MIT | いいえ |

## 配布フォルダ(`tools/build_dist.py`)に同梱されるもの
上の表でリポジトリに含まれない Open CASCADE とその依存DLL(パッケージ内の `THIRD-PARTY-NOTICES.txt` と `licenses/`)、
および CPython 3.12 ランタイム(PSF License、`python/LICENSE.txt`)。DLLは差し替え可能な別ファイルのままです。
他者へ配る場合のLGPL等の義務の確認は配布者が行ってください。

このリポジトリ自体のライセンスは未設定です(所有者の判断事項)。
参照CAD(`references/models`)は再配布権が未確認です。
