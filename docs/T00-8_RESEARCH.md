# T00-8 調査根拠
- Autodesk Generative model preparation: https://help.autodesk.com/cloudhelp/ENU/Fusion-GenerativeDesign/files/GD-MODEL-PREPARATION.htm — preserve/obstacle/starting geometry、簡略化した探索モデルと製造モデルの分離。固定点とkeepoutを先に定義する設計へ適用。
- Autodesk University Introduction to Generative Design: https://www.autodesk.com/autodesk-university/article/Fusion-360-Introduction-Generative-Design — 固定部、工具空間、掃引、荷重ケース、反復検証。電池交換・工具・タイヤ掃引へ適用。
- Autodesk University Seamless Generative Design to Manufacturing: https://www.autodesk.com/autodesk-university/article/Seamless-Generative-Design-Manufacturing-2019 — 最小肉厚、オーバーハング、質量/剛性目標。ローカルCADの設計原則として利用し、有料Fusion APIを必須にしない。
- Bambu Lab A1 mini quick start guide: https://cdn1.bambulab.com/documentation/quick-start-f507128172bdf/Quick%20start%20guide%20-%20A1%20mini-EN.pdf — 180×180×180mm、公称0.4mmノズル。実際の材料/プロファイルでスライス。公称寸法だけで印刷可としない。
- 現行 reports/t00-7/README.md、SESSION_HANDOFF.md、mechstudio/design/stack.py、search.py を確認。現行stackは立てるrear/frontを含む。駆動輪荷重0〜94%の不定性は優先課題。
- 既存参考機の画像・動画・STEPの詳細再解析はClaude Codeの実行タスク。今回の外部調査は設計方法と製造条件の根拠であり、WRO RoboMissionの実機強度や特定配置の優位性を証明しない。大会規則は対象年度/部門の公式文書を確認し、未確認の規則を固定しない。
