# 候補を落とす条件の一覧(自動生成: `tools/list_rules.py`)

分類: **必須**(大会規定・指定条件)、**物理**(干渉・組立・機能)、**未対応**(生成器の制限。他の配置は探索を続ける)、**設計値**(根拠が弱く、実機で見直す閾値)、**入力**、**情報**(不合格にはしない)。

## 探索1回で実際に起きた数

| 生成の拒否(数値は # に置換) | 件数 |
|---|---|
| モータの間 # mm に電池が入りません(トレッドを # mm 以上広げてください) | 72 |
| 大会の開始サイズ # mm を超えます(全長 約# mm) | 14 |
| 中央の後ろキャスターが、電池を引き出す道に立ちます | 12 |

| 不合格になった検査 | 件数 |
|---|---|
| tool_access | 18 |
| insertion_paths | 18 |
| support_balance | 10 |
| retention | 9 |
| hole_wall | 6 |
| interference | 4 |
| cable_pass_motor_lead_right | 3 |
| cable_clearance | 3 |
| solid_validity | 3 |
| screw_seats | 3 |
| cable_route | 1 |

## T00-7で撤廃・緩和した制約

| 以前 | 今 | 理由 |
|---|---|---|
| 体積重心が車輪とキャスターの間になければ不合格 | 質量の幅と接地点の多角形で、必ず倒れる場合だけ不合格 | 購入部品は体積から質量が分からず、印刷部品を無視していた |
| キャスターは1〜2個 | 1〜6個(板の配置は2個まで) | 個数だけで棄却する根拠がない |
| 中央積層は電池がモータ間に入る場合だけ | 入らなければモータの後ろに横置き | 局所の配置不能を全体の不能にしない |
| 端子2個分の奥行きがないモータ間隔は不合格 | 端子は胴の後端で半径方向。向きは固定穴と連動して選ぶ | 56.5 mm は端子込み(所有者回答) |
| 制御基板は上面、電池は間か後ろ | 基板は上面・後ろ立て・前立て、電池は間・後ろ・前・上面 | 配置を固定しない |

残る根拠の弱い条件は「設計値」の行です。端子の大きさ(仮値8 mm)に依存する不合格は、実物の端子を測ると変わる可能性があります。

## SOFT(順位を決めるだけで、落とさない)

| 項目 | 扱い |
|---|---|
| 全長 | 短いほど上位 |
| 部品点数 | 全長が同じなら少ないほど上位 |
| 安定余裕 | 10 mm 未満は不足分を全長に加算。倒れる可能性があれば +30 mm |
| 転倒する加速度 | 3 m/s² 未満は 1 m/s² ごとに +5 mm |
| 高さ | 70 mm を超える 1 mm ごとに +0.3 mm |
| 利用者の評価 | 評価した骨格系統を 1 点あたり 3 mm 上下 |

探索は、全長の下限が現在の最良(上の加算を含む)を超える候補を「skipped」にします。落としたのではなく、上位になれないため計算しません。

## 生成の拒否(DesignError)

| 場所 | 区分 | 根拠の種類 | 根拠 | 補足 | 内容 |
|---|---|---|---|---|---|
| design/arm.py:60 `rack_profile` | 生成器の制限 | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない |  | rack is shorter than one tooth |
| design/arm.py:114 `generate_lift` | UNKNOWN(入力待ち) | 入力 | 値や指定がないと計算できない |  | servo and lift_mm (5..150) are required |
| design/arm.py:221 `from_object` | UNKNOWN(入力待ち) | 入力 | 値や指定がないと計算できない |  | 対象物の寸法(mm)と質量(g)は正の数で指定してください |
| design/arm.py:223 `from_object` | UNKNOWN(入力待ち) | 入力 | 値や指定がないと計算できない |  | 対象物の形は box(箱)か cylinder(立てた円柱)で指定してください |
| design/arm.py:253 `generate` | UNKNOWN(入力待ち) | 入力 | 値や指定がないと計算できない |  | {name} is required |
| design/arm.py:255 `generate` | UNKNOWN(入力待ち) | 入力 | 値や指定がないと計算できない |  | stroke_mm must be 1..300 |
| design/arm.py:267 `generate` | UNKNOWN(入力待ち) | 入力 | 値や指定がないと計算できない |  | teeth 10..80 and module_mm 0.5..3 are required |
| design/arm.py:280 `generate` | UNKNOWN(入力待ち) | 入力 | 値や指定がないと計算できない |  | mechanism must be 'rack |
| design/arm.py:282 `generate` | 生成器の制限 | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない |  | a gripper needs an even number of teeth so both racks mesh |
| design/arm.py:286 `generate` | UNKNOWN(入力待ち) | 入力 | 値や指定がないと計算できない |  | {name} must be 0..150 |
| design/base.py:102 `make_params` | UNKNOWN(入力待ち) | 入力 | 値や指定がないと計算できない |  | invalid design rule: {key} |
| design/base.py:114 `selection` | UNKNOWN(入力待ち) | 入力 | 値や指定がないと計算できない |  | {component.name} の個数は 0〜16 の整数で指定してください |
| design/base.py:125 `selection` | 生成器の制限 | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない |  | {component.name} はベースに載せる部品ではありません |
| design/base.py:131 `selection` | UNKNOWN(入力待ち) | 入力 | 値や指定がないと計算できない |  | 独立2輪ベースには{label}が2個必要です(指定: {len(roles.get(role, []))}個) |
| design/base.py:134 `selection` | 生成器の制限 | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない |  | 左右の{label}は同じ部品にしてください |
| design/base.py:137 `selection` | UNKNOWN(入力待ち) | 入力 | 値や指定がないと計算できない |  | ベースには{label}が1個必要です(指定: {len(roles.get(role, []))}個) |
| design/base.py:141 `selection` | UNKNOWN(入力待ち) | 入力 | 値や指定がないと計算できない |  | キャスターは同じものを1〜6個指定してください(指定: {len(casters)}個) |
| design/base.py:144 `selection` | UNKNOWN(入力待ち) | 入力 | 値や指定がないと計算できない |  | サーボはアームの条件で指定します(ベースの部品には入れられません) |
| design/base.py:158 `motor_plug` | UNKNOWN(入力待ち) | 入力 | 値や指定がないと計算できない |  | motor_plug は up / front / rear / down で指定してください |
| design/base.py:206 `_pack` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | {item.key} is wider than the base |
| design/base.py:338 `generate` | 生成器の制限 | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない | その配置だけを外す。他の配置は探索を続ける | 板の配置はキャスター2個までです(3個以上は中央積層の骨格で生成します) |
| design/base.py:349 `generate` | UNKNOWN(入力待ち) | 入力 | 値や指定がないと計算できない |  | トレッド(track_mm)は 40〜600 mm で指定してください |
| design/base.py:359 `generate` | 生成器の制限 | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない |  | off-centre gearmotor shafts are not supported yet |
| design/base.py:362 `generate` | 生成器の制限 | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない |  | motor screw M{thread:g} is not supported (M3 or M2.5) |
| design/base.py:378 `generate` | HARD(設計値) | 設計値 | 最低地上高 5 mm などの設計規則 | 実機の床と段差で見直す | ground clearance {plate_bottom:.1f} mm is below the rule; use a larger wheel " f"or a thin |
| design/base.py:383 `generate` | 生成器の制限 | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない |  | 左右のモータの後端が当たります(トレッド track_mm を {1.0 - motor_gap:.1f} mm 以上広げてください) |
| design/base.py:386 `generate` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | motor screw counterbores would break into the boss hole |
| design/base.py:388 `generate` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | caster height {caster_h:g} mm exceeds the plate underside {plate_bottom:.1f} mm |
| design/base.py:392 `generate` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | the coupler cannot hold the axle screw beyond the motor shaft |
| design/base.py:394 `generate` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | rim diameter {rim_d:g} mm cannot be printed inside a {wheel_d:g} mm tyre |
| design/base.py:423 `generate` | 生成器の制限 | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない | その配置だけを外す。他の配置は探索を続ける | an upper level exists only with the controller on it |
| design/base.py:553 `place_sensors` | 生成器の制限 | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない |  | all line sensors must be the same part |
| design/base.py:561 `place_sensors` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | line sensors overlap at this pitch |
| design/base.py:564 `place_sensors` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | line sensor array is wider than the base |
| design/base.py:573 `place_sensors` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | line sensor does not fit under the plate |
| design/base.py:595 `generate` | 生成器の制限 | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない | その配置だけを外す。他の配置は探索を続ける | the base is too narrow for two casters |
| design/base.py:643 `generate` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | the arm's screws collide with parts under the plate |
| design/base.py:672 `generate` | HARD | 必須 | WRO 2026 の開始サイズ(mechstudio/library/rules/) | 大会指定があるときだけ | 大会の開始サイズ {limit[1]} mm を超えます(全長 約{overall:.0f} mm) |
| design/base.py:770 `generate` | 生成器の制限 | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない | その配置だけを外す。他の配置は探索を続ける | a board without mounting holes cannot go on the deck yet |
| design/base.py:827 `generate` | UNKNOWN(入力待ち) | 入力 | 値や指定がないと計算できない |  | line sensor height is unknown |
| design/base.py:833 `generate` | HARD(設計値) | 設計値 | 最低地上高 5 mm などの設計規則 | 実機の床と段差で見直す | sensor height {sensor_face:g} mm is outside the usable range |
| design/base.py:835 `generate` | HARD(設計値) | 設計値 | 最低地上高 5 mm などの設計規則 | 実機の床と段差で見直す | sensor height {sensor_face:g} mm leaves no room for its spacer |
| design/base.py:857 `generate` | HARD(設計値) | 設計値 | 最低地上高 5 mm などの設計規則 | 実機の床と段差で見直す | sensor height {wanted:g} mm is not reachable under this plate |
| design/base.py:928 `generate` | UNKNOWN(入力待ち) | 入力 | 値や指定がないと計算できない |  | extension_standard must be 'lego' or 'm3' |
| design/base.py:1018 `generate` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | controller deck is wider than the base |
| design/base.py:1028 `generate` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | deck pillar collides with a board standoff |
| design/base.py:1238 `_plan_split` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | no split line leaves room for two lap screws |
| design/base.py:1308 `layouts` | UNKNOWN(入力待ち) | 入力 | 値や指定がないと計算できない |  | architecture must be 'plate |
| design/mount.py:38 `__init__` | UNKNOWN(入力待ち) | 入力 | 値や指定がないと計算できない |  | the arm has no mount: {wanted.get('servo |
| design/mount.py:46 `__init__` | UNKNOWN(入力待ち) | 入力 | 値や指定がないと計算できない |  | arm.direction must be 'forward' or 'side' |
| design/pick.py:68 `generate` | UNKNOWN(入力待ち) | 入力 | 値や指定がないと計算できない |  | servo and lift_mm (5..150) are required |
| design/pick.py:70 `generate` | UNKNOWN(入力待ち) | 入力 | 値や指定がないと計算できない |  | つかむ対象の寸法(object の幅と高さ)が必要です |
| design/pick.py:79 `gripper_with` | UNKNOWN(入力待ち) | 入力 | 値や指定がないと計算できない |  | the gripper has no mount: {servo}.shaft_offset is unknown |
| design/stack.py:119 `generate` | UNKNOWN(入力待ち) | 入力 | 値や指定がないと計算できない |  | トレッド(track_mm)は 40〜600 mm で指定してください |
| design/stack.py:123 `generate` | 生成器の制限 | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない | その配置だけを外す。他の配置は探索を続ける | キャスター1個は前後に分けられません |
| design/stack.py:127 `generate` | UNKNOWN(入力待ち) | 入力 | 値や指定がないと計算できない |  | controller は top / rear / front で指定してください |
| design/stack.py:133 `generate` | 生成器の制限 | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない | その配置だけを外す | アームの一体化は、基板を立て、電池を天板に載せない箱型の骨格だけです |
| design/stack.py:137 `generate` | 生成器の制限 | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない | その配置だけを外す | この骨格にない電池の位置です |
| design/stack.py:139 `generate` | 生成器の制限 | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない | その配置だけを外す | 上面は制御基板が使っています |
| design/stack.py:152 `generate` | 生成器の制限 | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない |  | off-centre gearmotor shafts are not supported yet |
| design/stack.py:154 `generate` | 生成器の制限 | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない |  | motor screw M{thread:g} is not supported (M3 or M2.5) |
| design/stack.py:156 `generate` | 生成器の制限 | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない |  | 中央積層の骨格は、固定穴のある制御基板が必要です |
| design/stack.py:158 `generate` | 生成器の制限 | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない |  | 中央積層の骨格は、ネジ固定のラインセンサが必要です |
| design/stack.py:181 `generate` | HARD(設計値) | 設計値 | 最低地上高 5 mm などの設計規則 | 実機の床と段差で見直す | 電池の溝が最低地上高を下回ります |
| design/stack.py:184 `generate` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | モータの間 {motor_gap:.1f} mm に電池が入りません(トレッドを " f"{2 * across_w + 0.5 - motor_gap:.1f} mm 以上広げて |
| design/stack.py:192 `generate` | 生成器の制限 | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない | その配置だけを外す | モータの間 {motor_gap:.1f} mm に隔壁が入りません |
| design/stack.py:194 `generate` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない | 端子の寸法は仮値(未実測) | 下向きの端子は床板に当たります |
| design/stack.py:196 `generate` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | caster height exceeds the plate underside |
| design/stack.py:198 `generate` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | キャスターのねじが床に届きません |
| design/stack.py:202 `generate` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | the coupler cannot hold the axle screw beyond the motor shaft |
| design/stack.py:204 `generate` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | rim diameter {rim_d:g} mm cannot be printed inside a {wheel_d:g} mm tyre |
| design/stack.py:209 `generate` | 生成器の制限 | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない |  | 制御基板の固定穴が左右の側壁に届く幅です(トレッドを広げてください) |
| design/stack.py:227 `generate` | 生成器の制限 | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない |  | all line sensors must be the same part |
| design/stack.py:230 `generate` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | line sensors overlap at this pitch |
| design/stack.py:233 `generate` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | line sensor array is wider than the base |
| design/stack.py:245 `generate` | 生成器の制限 | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない | その配置だけを外す | 立てた制御基板が左右の側壁の間に入りません |
| design/stack.py:261 `generate` | 生成器の制限 | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない | その配置だけを外す | 電池が左右の側壁の間に横向きで入りません |
| design/stack.py:297 `row` | 生成器の制限 | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない | その配置だけを外す。他の配置は探索を続ける | 中央の後ろキャスターが、電池を引き出す道に立ちます |
| design/stack.py:312 `row` | 生成器の制限 | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない | その配置だけを外す。他の配置は探索を続ける | この幅にキャスターが並びきりません |
| design/stack.py:325 `row` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | キャスターが車軸に近すぎます |
| design/stack.py:383 `generate` | 生成器の制限 | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない | その配置だけを外す | アームのねじが天板のねじと重なります |
| design/stack.py:405 `generate` | HARD | 必須 | WRO 2026 の開始サイズ(mechstudio/library/rules/) | 大会指定があるときだけ | 大会の開始サイズ {limit[1]} mm を超えます(全長 約{length:.0f} mm) |
| design/stack.py:619 `generate` | UNKNOWN(入力待ち) | 入力 | 値や指定がないと計算できない |  | line sensor height is unknown |
| design/stack.py:624 `generate` | HARD(設計値) | 設計値 | 最低地上高 5 mm などの設計規則 | 実機の床と段差で見直す | sensor height {sensor_face:g} mm cannot be mounted under this floor |
| design/stack.py:690 `generate` | UNKNOWN(入力待ち) | 入力 | 値や指定がないと計算できない |  | extension_standard must be 'lego' or 'm3' |
| design/stack.py:807 `generate` | 生成器の制限 | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない |  | a second board with screw holes is not supported on this frame |
| design/stack.py:847 `generate` | 生成器の制限 | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない | その配置だけを外す。他の配置は探索を続ける | 基板の固定穴が近すぎて前後の横梁に分けられません |
| verify/competition.py:28 `selected` | UNKNOWN(入力待ち) | 入力 | 値や指定がないと計算できない |  | 大会規定の指定が不明です: {name} |

## 検査(report.add)

| ID | 場所 | 区分 | 根拠の種類 | 根拠 |
|---|---|---|---|---|
| drive_speed | design/arm.py:72 `_speed` | UNKNOWN(不合格にしない) | 情報 | モータの特性が未登録 |
| drive_speed | design/arm.py:75 `_speed` | UNKNOWN(不合格にしない) | 情報 | モータの特性が未登録 |
| hold | design/arm.py:84 `_check_holder` | UNKNOWN(不合格にしない) | 情報 | 保持力は実機で確認 |
| hold | design/arm.py:104 `_check_holder` | UNKNOWN(不合格にしない) | 情報 | 保持力は実機で確認 |
| solid_validity | design/arm.py:126 `generate_lift` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| stroke | design/arm.py:128 `generate_lift` | HARD | 必須 | 指定した移動量 |
| drive_force | design/arm.py:138 `generate_lift` | UNKNOWN(不合格にしない) | 情報 | トルクが未登録なら判定しない |
| drive_force | design/arm.py:140 `generate_lift` | UNKNOWN(不合格にしない) | 情報 | トルクが未登録なら判定しない |
| drive_force | design/arm.py:145 `generate_lift` | UNKNOWN(不合格にしない) | 情報 | トルクが未登録なら判定しない |
| motion_clearance | design/arm.py:170 `generate_lift` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| horn_coupling | design/arm.py:173 `generate_lift` | UNKNOWN(不合格にしない) | 情報 | ホーン形状は実物で確認 |
| joint_wear | design/arm.py:179 `generate_lift` | UNKNOWN(不合格にしない) | 情報 | 耐久は実機 |
| strength | design/arm.py:180 `generate_lift` | UNKNOWN(不合格にしない) | 情報 | 解析していない |
| stroke | design/arm.py:315 `generate` | HARD | 必須 | 指定した移動量 |
| drive_force | design/arm.py:322 `generate` | UNKNOWN(不合格にしない) | 情報 | トルクが未登録なら判定しない |
| drive_force | design/arm.py:324 `generate` | UNKNOWN(不合格にしない) | 情報 | トルクが未登録なら判定しない |
| drive_force | design/arm.py:327 `generate` | UNKNOWN(不合格にしない) | 情報 | トルクが未登録なら判定しない |
| servo_mount | design/arm.py:337 `generate` | UNKNOWN(不合格にしない) | 情報 | サーボの寸法が未確定 |
| rack_retention | design/arm.py:339 `generate` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| horn_coupling | design/arm.py:341 `generate` | UNKNOWN(不合格にしない) | 情報 | ホーン形状は実物で確認 |
| solid_validity | design/arm.py:353 `generate` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| undercut | design/arm.py:357 `generate` | HARD(設計値) | 設計値 | 歯形の設計値 |
| horn_coupling | design/arm.py:359 `generate` | UNKNOWN(不合格にしない) | 情報 | ホーン形状は実物で確認 |
| strength | design/arm.py:365 `generate` | UNKNOWN(不合格にしない) | 情報 | 解析していない |
| interference | design/arm.py:398 `_sweep` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| motion_gear_mesh | design/arm.py:416 `_sweep` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| motion_clearance | design/arm.py:418 `_sweep` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| rack_retention | design/arm.py:429 `_sweep` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| end_stops | design/arm.py:433 `_sweep` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| jaw_range | design/arm.py:440 `_sweep` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| solid_validity | design/pick.py:192 `generate` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| stroke | design/pick.py:194 `generate` | HARD | 必須 | 指定した移動量 |
| floor_clearance | design/pick.py:197 `generate` | HARD(設計値) | 設計値 | 床とのすきま |
| drive_force | design/pick.py:206 `generate` | UNKNOWN(不合格にしない) | 情報 | トルクが未登録なら判定しない |
| drive_force | design/pick.py:208 `generate` | UNKNOWN(不合格にしない) | 情報 | トルクが未登録なら判定しない |
| drive_force | design/pick.py:214 `generate` | UNKNOWN(不合格にしない) | 情報 | トルクが未登録なら判定しない |
| moving_lead | design/pick.py:223 `generate` | UNKNOWN(不合格にしない) | 情報 | 可動部の配線は実機 |
| horn_coupling | design/pick.py:225 `generate` | UNKNOWN(不合格にしない) | 情報 | ホーン形状は実物で確認 |
| joint_wear | design/pick.py:231 `generate` | UNKNOWN(不合格にしない) | 情報 | 耐久は実機 |
| strength | design/pick.py:232 `generate` | UNKNOWN(不合格にしない) | 情報 | 解析していない |
| motion_clearance | design/pick.py:319 `_motion` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| pick_sequence | design/pick.py:380 `_sequence` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| pick_fore_aft | design/pick.py:384 `_sequence` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| pick_hold | design/pick.py:386 `_sequence` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| retention | verify/assembly.py:126 `check_retention` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| retention_adhesive | verify/assembly.py:129 `check_retention` | UNKNOWN(不合格にしない) | 情報 | 固定の強さは実機で確認 |
| retention_plugged | verify/assembly.py:132 `check_retention` | UNKNOWN(不合格にしない) | 情報 | 固定の強さは実機で確認 |
| retention_friction | verify/assembly.py:135 `check_retention` | UNKNOWN(不合格にしない) | 情報 | 固定の強さは実機で確認 |
| screw_engagement | verify/assembly.py:201 `check_fasteners` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| screw_seats | verify/assembly.py:204 `check_fasteners` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| tool_access | verify/assembly.py:242 `check_tool_access` | HARD(設計値) | 設計値 | 工具径と長さの設計値 |
| insertion_paths | verify/assembly.py:270 `check_insertion` | HARD | 物理 | 直線で挿入できる経路がない |
| wheel_coupling | verify/assembly.py:300 `check_wheel_keying` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| arm_on_base_motion | verify/base.py:77 `_check_mounted_arm` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| arm_reach | verify/base.py:98 `_check_reach` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| arm_grasp | verify/base.py:114 `_check_grasp` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| arm_grasp | verify/base.py:157 `_check_grasp` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| arm_carry | verify/base.py:165 `_check_grasp` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| arm_grip_force | verify/base.py:168 `_check_grasp` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| arm_grasp | verify/base.py:177 `_check_pick` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| arm_grasp | verify/base.py:216 `_check_pick` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| arm_carry | verify/base.py:223 `_check_pick` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| arm_grip_force | verify/base.py:226 `_check_pick` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| solid_validity | verify/base.py:244 `verify` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| component_count | verify/base.py:252 `verify` | HARD | 必須 | 指定した個数を全て載せる |
| motor_mount_holes | verify/base.py:278 `verify` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| controller_holes | verify/base.py:303 `verify` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| controller_holes | verify/base.py:308 `verify` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| interference | verify/base.py:325 `verify` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| tire_clearance | verify/base.py:339 `verify` | HARD(設計値) | 設計値 | タイヤの隙間 1.5 mm |
| track | verify/base.py:347 `verify` | HARD | 必須 | 指定トレッドを変えない |
| shaft_engagement | verify/base.py:354 `verify` | HARD(設計値) | 設計値 | 軸のかかり 4 mm |
| hole_wall | verify/base.py:370 `verify` | HARD(設計値) | 設計値 | 穴の周囲の肉 1.2 mm |
| cable_pass_ | verify/base.py:384 `verify` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| motor_plug_envelope | verify/base.py:389 `verify` | UNKNOWN(不合格にしない) | 情報 | 端子の胴からの張り出しは未実測 |
| ground_clearance | verify/base.py:399 `verify` | HARD(設計値) | 設計値 | 最低地上高 5 mm |
| ground_contact | verify/base.py:404 `verify` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| support_balance | verify/base.py:411 `verify` | HARD | 物理 | 全質量の範囲で必ず倒れる場合だけ不合格。それ以外は未確定 |
| dynamic_stability | verify/base.py:418 `verify` | UNKNOWN(不合格にしない) | 情報 | 加速度の指定がないので判定しない |
| caster_contact | verify/base.py:423 `verify` | UNKNOWN(不合格にしない) | 情報 | 接地の公差は実物で確認 |
| line_sensor_height | verify/base.py:431 `verify` | UNKNOWN(不合格にしない) | 情報 | 適正距離の確認は実機 |
| build_volume | verify/base.py:440 `verify` | HARD | 必須 | 造形機の造形範囲 |
| build_volume | verify/base.py:443 `verify` | HARD | 必須 | 造形機の造形範囲 |
| max_size | verify/base.py:449 `verify` | HARD | 必須 | 指定の最大外形 |
| symmetry | verify/base.py:460 `verify` | HARD | 必須 | 左右対称を「厳密」にしたときだけ不合格にする |
| strength | verify/base.py:464 `verify` | UNKNOWN(不合格にしない) | 情報 | 解析していない |
| print_fit | verify/base.py:465 `verify` | UNKNOWN(不合格にしない) | 情報 | 試し刷りが必要 |
| breadboard_mount | verify/base.py:519 `_check_breadboard` | HARD | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| header_fit | verify/base.py:523 `_check_breadboard` | UNKNOWN(不合格にしない) | 情報 | 穴位置は実物で確認 |
| competition_rules | verify/competition.py:35 `check` | HARD | 必須 | WRO 2026 の規定 |
| wro_start_size | verify/competition.py:51 `check` | HARD | 必須 | WRO 2026 の規定 |
| expanded_size | verify/competition.py:59 `check` | HARD | 必須 | WRO 2026 の規定 |
| wro_motor_count | verify/competition.py:65 `check` | HARD | 必須 | WRO 2026 の規定 |
| wro_weight | verify/competition.py:69 `check` | HARD | 必須 | WRO 2026 の規定 |
| cable_ports | verify/wiring.py:128 `check_routes` | HARD | 物理 | 配線の径と端子の大きさは仮値 |
| cable_route | verify/wiring.py:130 `check_routes` | HARD | 物理 | 配線の径と端子の大きさは仮値 |
| cable_clearance | verify/wiring.py:132 `check_routes` | HARD | 物理 | 配線の径と端子の大きさは仮値 |
| cable_bend | verify/wiring.py:135 `check_routes` | HARD | 物理 | 配線の径と端子の大きさは仮値 |
| cable_bend | verify/wiring.py:139 `check_routes` | HARD | 物理 | 配線の径と端子の大きさは仮値 |
| cable_fixation | verify/wiring.py:179 `_check_clips` | HARD | 物理 | 配線の径と端子の大きさは仮値 |
| cable_fixation | verify/wiring.py:182 `_check_clips` | HARD | 物理 | 配線の径と端子の大きさは仮値 |
