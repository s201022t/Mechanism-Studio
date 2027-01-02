# T00-8 外部の技術資料(2027-01-02調査)

公開ページで確認した値と、このソフトの設計値の対照です。資料の値は一般的なFDMの目安で、この機種・材料(A1 mini、PLA)の実測ではありません。

## 本文を読んだ資料
| 資料 | 記載 | 当ソフト | 判断 |
|---|---|---|---|
| [Hubs: How to design parts for FDM](https://www.hubs.com/knowledge-base/how-design-parts-fdm-3d-printing/) | 張り出しは通常45°まで。橋渡しは5 mmを超えると垂れや跡が出ることがある。縦穴は小さめに仕上がる | 下向き45°超の面積で判定(`print_support`)。橋渡しの長さは見ていない | 電池のくぼみの底(幅約106 mmの天井)は目安を大きく超えるので形を変える |
| [Prusa: Modeling with 3D printing in mind](https://help.prusa3d.com/article/modeling-with-3d-printing-in-mind_164135) | 張り出し45〜60°。0.4 mmノズルで外周1本0.45 mm、3本1.35 mm。精度は0.2 mm以上、可動部のすきまは0.3 mmから。造形方向で強さが違う | 最小肉厚1.2 mm、分割部のすきま0.2 mm、ボスのすきま0.25 mm | 大きくは外れない。はめ合いは試し刷りで確かめるまでUNKNOWN |
| [WRO Future Engineers Getting Started: Chassis](https://world-robot-olympiad-association.github.io/future-engineers-gs/p01-chassis) | 後輪固定・前輪操舵の例。重量配分や固定の数値はなし | 左右独立駆動+キャスター(所有者の指定) | 反映する数値はない |

## 検索結果の要約だけで、本文は確認していないもの
- M3の直接タップとインサートの引き抜き差は小さいという試験の紹介がある([Embedded Computing](https://www.embeddedcomputing.com/home-page/3d-printed-fasteners-part-1-inserts) は403で読めていない)。PLAの下穴径の根拠は見つからず、下穴2.6 mmは設計値のままUNKNOWN。
- 板の補強はリブで曲げ剛性が大きく上がるという一般論はあるが、FDMで菱形格子と他のリブ配置を比べた資料は見つからない。当ソフトの比較は自前の梁格子モデル(相対値)だけが根拠。
- 二輪+キャスターのWRO機の重量配分を数値で示した公開資料は見つからない。

## 残る問題
- `print_support` は面積の合計で判定するため、長い橋渡しでも400 mm²以下なら合格になります。長さの判定は未実装です。
- 下穴、はめ合い、層方向の強度は印刷した試験片で確かめる必要があります。
