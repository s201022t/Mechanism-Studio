# 技術選定(2026-12-30)

所有者の開始指示に基づく選定。数値は開発PC(i5-4670 / RAM 7.9 GB / GTX 970 / Windows 10)での実測。

| 層 | 採用 | ライセンス | 理由 |
|---|---|---|---|
| CADカーネル | Open CASCADE (`cadquery-ocp-novtk` 8.0.1.2.0) | バインディング Apache-2.0 / OCCT LGPL-2.1 + OCCT例外 | B-repとSTEP入出力。VTK無し版で依存を最小化 |
| 言語 | Python 3.12 | PSF | OCPの対応版があり、追加依存が少ない |
| 画面 | ローカルHTTPサーバ(標準ライブラリ) + three.js | three.js MIT | UIと形状計算をプロセス分離できる。外部通信なし |
| テスト | pytest | MIT | |

比較して採らなかったもの: `build123d` / `CadQuery`(同じOCCT上の高水準API。現状の形状操作は薄いラッパーで足り、依存が増える)、Electron(配布サイズとメモリ)、PySide6+VTK(依存が大きい)。

LGPL: OCCTは動的リンクのDLLのまま同梱し、差し替え可能な状態で配布する必要がある。配布物を作る段階でライセンス文を同梱する(未実施)。

## POC実測
- `tests/test_cad_poc.py`: 穴径・位置、体積の解析値一致、STEP往復、STL閉合性と単位、再現性、干渉体積、壊れたSTEPの拒否。
- 参照STEP 11点は全て読み込み成功。解析全体で約3分半(表面対称率の計算が大半)。
