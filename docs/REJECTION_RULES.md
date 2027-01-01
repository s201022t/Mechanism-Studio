# 候補を落とす条件の一覧(自動生成: `tools/list_rules.py`)

分類: **必須**(大会規定・指定条件)、**物理**(干渉・組立・機能)、**未対応**(生成器の制限。他の配置は探索を続ける)、**設計値**(根拠が弱く、実機で見直す閾値)、**入力**、**情報**(不合格にはしない)。

## 探索1回で実際に起きた数

| 生成の拒否(数値は # に置換) | 件数 |
|---|---|
| 大会の開始サイズ # mm を超えます(全長 約# mm) | 28 |
| モータの間 # mm に電池が入りません(トレッドを # mm 以上広げてください) | 24 |
| 中央の後ろキャスターが、電池を引き出す道に立ちます | 4 |

| 不合格になった検査 | 件数 |
|---|---|
| cable_clearance | 2 |
| support_balance | 1 |

## T00-7で撤廃・緩和した制約

| 以前 | 今 | 理由 |
|---|---|---|
| 体積重心が車輪とキャスターの間になければ不合格 | 質量の幅と接地点の多角形で、必ず倒れる場合だけ不合格 | 購入部品は体積から質量が分からず、印刷部品を無視していた |
| キャスターは1〜2個 | 1〜6個(板の配置は2個まで) | 個数だけで棄却する根拠がない |
| 中央積層は電池がモータ間に入る場合だけ | 入らなければモータの後ろに横置き | 局所の配置不能を全体の不能にしない |

残る根拠の弱い条件は「設計値」の行です。端子の大きさ(仮値8 mm)に依存する不合格は、実物の端子を測ると変わる可能性があります。

## 生成の拒否(DesignError)

| 場所 | 分類 | 根拠 | 補足 | 内容 |
|---|---|---|---|---|
| design/arm.py:60 `rack_profile` | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない |  | rack is shorter than one tooth |
| design/arm.py:114 `generate_lift` | 入力 | 値や指定がないと計算できない |  | servo and lift_mm (5..150) are required |
| design/arm.py:221 `from_object` | 入力 | 値や指定がないと計算できない |  | 対象物の寸法(mm)と質量(g)は正の数で指定してください |
| design/arm.py:223 `from_object` | 入力 | 値や指定がないと計算できない |  | 対象物の形は box(箱)か cylinder(立てた円柱)で指定してください |
| design/arm.py:253 `generate` | 入力 | 値や指定がないと計算できない |  | {name} is required |
| design/arm.py:255 `generate` | 入力 | 値や指定がないと計算できない |  | stroke_mm must be 1..300 |
| design/arm.py:267 `generate` | 入力 | 値や指定がないと計算できない |  | teeth 10..80 and module_mm 0.5..3 are required |
| design/arm.py:280 `generate` | 入力 | 値や指定がないと計算できない |  | mechanism must be 'rack |
| design/arm.py:282 `generate` | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない |  | a gripper needs an even number of teeth so both racks mesh |
| design/arm.py:286 `generate` | 入力 | 値や指定がないと計算できない |  | {name} must be 0..150 |
| design/base.py:102 `make_params` | 入力 | 値や指定がないと計算できない |  | invalid design rule: {key} |
| design/base.py:114 `selection` | 入力 | 値や指定がないと計算できない |  | {component.name} の個数は 0〜16 の整数で指定してください |
| design/base.py:125 `selection` | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない |  | {component.name} はベースに載せる部品ではありません |
| design/base.py:131 `selection` | 入力 | 値や指定がないと計算できない |  | 独立2輪ベースには{label}が2個必要です(指定: {len(roles.get(role, []))}個) |
| design/base.py:134 `selection` | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない |  | 左右の{label}は同じ部品にしてください |
| design/base.py:137 `selection` | 入力 | 値や指定がないと計算できない |  | ベースには{label}が1個必要です(指定: {len(roles.get(role, []))}個) |
| design/base.py:141 `selection` | 入力 | 値や指定がないと計算できない |  | キャスターは同じものを1〜6個指定してください(指定: {len(casters)}個) |
| design/base.py:144 `selection` | 入力 | 値や指定がないと計算できない |  | サーボはアームの条件で指定します(ベースの部品には入れられません) |
| design/base.py:189 `_pack` | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | {item.key} is wider than the base |
| design/base.py:321 `generate` | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない | その配置だけを外す。他の配置は探索を続ける | 板の配置はキャスター2個までです(3個以上は中央積層の骨格で生成します) |
| design/base.py:332 `generate` | 入力 | 値や指定がないと計算できない |  | トレッド(track_mm)は 40〜600 mm で指定してください |
| design/base.py:342 `generate` | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない |  | off-centre gearmotor shafts are not supported yet |
| design/base.py:345 `generate` | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない |  | motor screw M{thread:g} is not supported (M3 or M2.5) |
| design/base.py:361 `generate` | 設計値 | 最低地上高 5 mm などの設計規則 | 実機の床と段差で見直す | ground clearance {plate_bottom:.1f} mm is below the rule; use a larger wheel " f"or a thin |
| design/base.py:364 `generate` | 物理 | 部品や印刷物が重なる・入らない・固定できない | 端子の寸法は仮値(未実測) | motor rear gap {motor_gap:.1f} mm cannot take two connectors of depth {conn[2]:g} mm; " f" |
| design/base.py:367 `generate` | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | motor screw counterbores would break into the boss hole |
| design/base.py:369 `generate` | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | caster height {caster_h:g} mm exceeds the plate underside {plate_bottom:.1f} mm |
| design/base.py:373 `generate` | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | the coupler cannot hold the axle screw beyond the motor shaft |
| design/base.py:375 `generate` | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | rim diameter {rim_d:g} mm cannot be printed inside a {wheel_d:g} mm tyre |
| design/base.py:404 `generate` | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない | その配置だけを外す。他の配置は探索を続ける | an upper level exists only with the controller on it |
| design/base.py:534 `place_sensors` | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない |  | all line sensors must be the same part |
| design/base.py:542 `place_sensors` | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | line sensors overlap at this pitch |
| design/base.py:545 `place_sensors` | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | line sensor array is wider than the base |
| design/base.py:554 `place_sensors` | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | line sensor does not fit under the plate |
| design/base.py:576 `generate` | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない | その配置だけを外す。他の配置は探索を続ける | the base is too narrow for two casters |
| design/base.py:624 `generate` | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | the arm's screws collide with parts under the plate |
| design/base.py:653 `generate` | 必須 | WRO 2026 の開始サイズ(mechstudio/library/rules/) | 大会指定があるときだけ | 大会の開始サイズ {limit[1]} mm を超えます(全長 約{overall:.0f} mm) |
| design/base.py:751 `generate` | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない | その配置だけを外す。他の配置は探索を続ける | a board without mounting holes cannot go on the deck yet |
| design/base.py:808 `generate` | 入力 | 値や指定がないと計算できない |  | line sensor height is unknown |
| design/base.py:814 `generate` | 設計値 | 最低地上高 5 mm などの設計規則 | 実機の床と段差で見直す | sensor height {sensor_face:g} mm is outside the usable range |
| design/base.py:816 `generate` | 設計値 | 最低地上高 5 mm などの設計規則 | 実機の床と段差で見直す | sensor height {sensor_face:g} mm leaves no room for its spacer |
| design/base.py:838 `generate` | 設計値 | 最低地上高 5 mm などの設計規則 | 実機の床と段差で見直す | sensor height {wanted:g} mm is not reachable under this plate |
| design/base.py:909 `generate` | 入力 | 値や指定がないと計算できない |  | extension_standard must be 'lego' or 'm3' |
| design/base.py:999 `generate` | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | controller deck is wider than the base |
| design/base.py:1009 `generate` | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | deck pillar collides with a board standoff |
| design/base.py:1219 `_plan_split` | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | no split line leaves room for two lap screws |
| design/base.py:1289 `layouts` | 入力 | 値や指定がないと計算できない |  | architecture must be 'plate |
| design/mount.py:38 `__init__` | 入力 | 値や指定がないと計算できない |  | the arm has no mount: {wanted.get('servo |
| design/mount.py:46 `__init__` | 入力 | 値や指定がないと計算できない |  | arm.direction must be 'forward' or 'side' |
| design/pick.py:68 `generate` | 入力 | 値や指定がないと計算できない |  | servo and lift_mm (5..150) are required |
| design/pick.py:70 `generate` | 入力 | 値や指定がないと計算できない |  | つかむ対象の寸法(object の幅と高さ)が必要です |
| design/pick.py:79 `gripper_with` | 入力 | 値や指定がないと計算できない |  | the gripper has no mount: {servo}.shaft_offset is unknown |
| design/stack.py:108 `generate` | 入力 | 値や指定がないと計算できない |  | トレッド(track_mm)は 40〜600 mm で指定してください |
| design/stack.py:111 `generate` | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない |  | 中央積層の骨格はアームの一体化に未対応です(アーム付きは板の配置で生成します) |
| design/stack.py:114 `generate` | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない | その配置だけを外す。他の配置は探索を続ける | キャスター1個は前後に分けられません |
| design/stack.py:127 `generate` | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない |  | off-centre gearmotor shafts are not supported yet |
| design/stack.py:129 `generate` | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない |  | motor screw M{thread:g} is not supported (M3 or M2.5) |
| design/stack.py:131 `generate` | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない |  | 中央積層の骨格は、固定穴のある制御基板が必要です |
| design/stack.py:133 `generate` | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない |  | 中央積層の骨格は、ネジ固定のラインセンサが必要です |
| design/stack.py:157 `generate` | 設計値 | 最低地上高 5 mm などの設計規則 | 実機の床と段差で見直す | 電池の溝が最低地上高を下回ります |
| design/stack.py:160 `generate` | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | モータの間 {motor_gap:.1f} mm に電池が入りません(トレッドを " f"{2 * across_w + 0.5 - motor_gap:.1f} mm 以上広げて |
| design/stack.py:163 `generate` | 物理 | 部品や印刷物が重なる・入らない・固定できない | 端子の寸法は仮値(未実測) | motor rear gap cannot take two connectors |
| design/stack.py:166 `generate` | 物理 | 部品や印刷物が重なる・入らない・固定できない | 端子の寸法は仮値(未実測) | モータの間 {motor_gap:.1f} mm に端子2個と隔壁が入りません |
| design/stack.py:168 `generate` | 物理 | 部品や印刷物が重なる・入らない・固定できない | 端子の寸法は仮値(未実測) | 電池の上面 {pack_top:.1f} mm がモータの端子(下面 {plug_bottom:.1f} mm)に当たります |
| design/stack.py:171 `generate` | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | caster height exceeds the plate underside |
| design/stack.py:173 `generate` | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | キャスターのねじが床に届きません |
| design/stack.py:177 `generate` | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | the coupler cannot hold the axle screw beyond the motor shaft |
| design/stack.py:179 `generate` | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | rim diameter {rim_d:g} mm cannot be printed inside a {wheel_d:g} mm tyre |
| design/stack.py:187 `generate` | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない |  | 制御基板の固定穴が左右の側壁に届く幅です(トレッドを広げてください) |
| design/stack.py:205 `generate` | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない |  | all line sensors must be the same part |
| design/stack.py:208 `generate` | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | line sensors overlap at this pitch |
| design/stack.py:211 `generate` | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | line sensor array is wider than the base |
| design/stack.py:226 `generate` | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない |  | 電池が左右の側壁の間に横向きで入りません |
| design/stack.py:246 `row` | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない | その配置だけを外す。他の配置は探索を続ける | 中央の後ろキャスターが、電池を引き出す道に立ちます |
| design/stack.py:259 `row` | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない | その配置だけを外す。他の配置は探索を続ける | この幅にキャスターが並びきりません |
| design/stack.py:272 `row` | 物理 | 部品や印刷物が重なる・入らない・固定できない |  | キャスターが車軸に近すぎます |
| design/stack.py:306 `generate` | 必須 | WRO 2026 の開始サイズ(mechstudio/library/rules/) | 大会指定があるときだけ | 大会の開始サイズ {limit[1]} mm を超えます(全長 約{length:.0f} mm) |
| design/stack.py:444 `generate` | 入力 | 値や指定がないと計算できない |  | line sensor height is unknown |
| design/stack.py:449 `generate` | 設計値 | 最低地上高 5 mm などの設計規則 | 実機の床と段差で見直す | sensor height {sensor_face:g} mm cannot be mounted under this floor |
| design/stack.py:515 `generate` | 入力 | 値や指定がないと計算できない |  | extension_standard must be 'lego' or 'm3' |
| design/stack.py:603 `generate` | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない |  | a second board with screw holes is not supported on this frame |
| design/stack.py:642 `generate` | 未対応 | 生成器がその形を作れない。物理的に不可能という意味ではない | その配置だけを外す。他の配置は探索を続ける | 基板の固定穴が近すぎて前後の横梁に分けられません |
| verify/competition.py:28 `selected` | 入力 | 値や指定がないと計算できない |  | 大会規定の指定が不明です: {name} |

## 検査(report.add)

| ID | 場所 | 分類 | 根拠 |
|---|---|---|---|
| drive_speed | design/arm.py:72 `_speed` | 情報 | モータの特性が未登録 |
| drive_speed | design/arm.py:75 `_speed` | 情報 | モータの特性が未登録 |
| hold | design/arm.py:84 `_check_holder` | 情報 | 保持力は実機で確認 |
| hold | design/arm.py:104 `_check_holder` | 情報 | 保持力は実機で確認 |
| solid_validity | design/arm.py:126 `generate_lift` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| stroke | design/arm.py:128 `generate_lift` | 必須 | 指定した移動量 |
| drive_force | design/arm.py:138 `generate_lift` | 情報 | トルクが未登録なら判定しない |
| drive_force | design/arm.py:140 `generate_lift` | 情報 | トルクが未登録なら判定しない |
| drive_force | design/arm.py:145 `generate_lift` | 情報 | トルクが未登録なら判定しない |
| motion_clearance | design/arm.py:170 `generate_lift` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| horn_coupling | design/arm.py:173 `generate_lift` | 情報 | ホーン形状は実物で確認 |
| joint_wear | design/arm.py:179 `generate_lift` | 情報 | 耐久は実機 |
| strength | design/arm.py:180 `generate_lift` | 情報 | 解析していない |
| stroke | design/arm.py:315 `generate` | 必須 | 指定した移動量 |
| drive_force | design/arm.py:322 `generate` | 情報 | トルクが未登録なら判定しない |
| drive_force | design/arm.py:324 `generate` | 情報 | トルクが未登録なら判定しない |
| drive_force | design/arm.py:327 `generate` | 情報 | トルクが未登録なら判定しない |
| servo_mount | design/arm.py:337 `generate` | 情報 | サーボの寸法が未確定 |
| rack_retention | design/arm.py:339 `generate` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| horn_coupling | design/arm.py:341 `generate` | 情報 | ホーン形状は実物で確認 |
| solid_validity | design/arm.py:353 `generate` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| undercut | design/arm.py:357 `generate` | 設計値 | 歯形の設計値 |
| horn_coupling | design/arm.py:359 `generate` | 情報 | ホーン形状は実物で確認 |
| strength | design/arm.py:365 `generate` | 情報 | 解析していない |
| interference | design/arm.py:398 `_sweep` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| motion_gear_mesh | design/arm.py:416 `_sweep` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| motion_clearance | design/arm.py:418 `_sweep` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| rack_retention | design/arm.py:429 `_sweep` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| end_stops | design/arm.py:433 `_sweep` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| jaw_range | design/arm.py:440 `_sweep` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| solid_validity | design/pick.py:192 `generate` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| stroke | design/pick.py:194 `generate` | 必須 | 指定した移動量 |
| floor_clearance | design/pick.py:197 `generate` | 設計値 | 床とのすきま |
| drive_force | design/pick.py:206 `generate` | 情報 | トルクが未登録なら判定しない |
| drive_force | design/pick.py:208 `generate` | 情報 | トルクが未登録なら判定しない |
| drive_force | design/pick.py:214 `generate` | 情報 | トルクが未登録なら判定しない |
| moving_lead | design/pick.py:223 `generate` | 情報 | 可動部の配線は実機 |
| horn_coupling | design/pick.py:225 `generate` | 情報 | ホーン形状は実物で確認 |
| joint_wear | design/pick.py:231 `generate` | 情報 | 耐久は実機 |
| strength | design/pick.py:232 `generate` | 情報 | 解析していない |
| motion_clearance | design/pick.py:319 `_motion` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| pick_sequence | design/pick.py:380 `_sequence` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| pick_fore_aft | design/pick.py:384 `_sequence` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| pick_hold | design/pick.py:386 `_sequence` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| retention | verify/assembly.py:126 `check_retention` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| retention_adhesive | verify/assembly.py:129 `check_retention` | 情報 | 固定の強さは実機で確認 |
| retention_plugged | verify/assembly.py:132 `check_retention` | 情報 | 固定の強さは実機で確認 |
| retention_friction | verify/assembly.py:135 `check_retention` | 情報 | 固定の強さは実機で確認 |
| screw_engagement | verify/assembly.py:201 `check_fasteners` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| screw_seats | verify/assembly.py:204 `check_fasteners` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| tool_access | verify/assembly.py:242 `check_tool_access` | 設計値 | 工具径と長さの設計値 |
| insertion_paths | verify/assembly.py:270 `check_insertion` | 物理 | 直線で挿入できる経路がない |
| wheel_coupling | verify/assembly.py:300 `check_wheel_keying` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| arm_on_base_motion | verify/base.py:77 `_check_mounted_arm` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| arm_reach | verify/base.py:98 `_check_reach` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| arm_grasp | verify/base.py:114 `_check_grasp` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| arm_grasp | verify/base.py:157 `_check_grasp` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| arm_carry | verify/base.py:165 `_check_grasp` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| arm_grip_force | verify/base.py:168 `_check_grasp` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| arm_grasp | verify/base.py:177 `_check_pick` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| arm_grasp | verify/base.py:216 `_check_pick` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| arm_carry | verify/base.py:223 `_check_pick` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| arm_grip_force | verify/base.py:226 `_check_pick` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| solid_validity | verify/base.py:244 `verify` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| component_count | verify/base.py:252 `verify` | 必須 | 指定した個数を全て載せる |
| motor_mount_holes | verify/base.py:276 `verify` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| controller_holes | verify/base.py:298 `verify` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| controller_holes | verify/base.py:303 `verify` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| interference | verify/base.py:320 `verify` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| tire_clearance | verify/base.py:334 `verify` | 設計値 | タイヤの隙間 1.5 mm |
| track | verify/base.py:342 `verify` | 必須 | 指定トレッドを変えない |
| shaft_engagement | verify/base.py:349 `verify` | 設計値 | 軸のかかり 4 mm |
| hole_wall | verify/base.py:365 `verify` | 設計値 | 穴の周囲の肉 1.2 mm |
| cable_pass_ | verify/base.py:379 `verify` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| motor_plug_direction | verify/base.py:384 `verify` | 情報 | 端子の向きは実物で確認 |
| ground_clearance | verify/base.py:393 `verify` | 設計値 | 最低地上高 5 mm |
| ground_contact | verify/base.py:398 `verify` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| support_balance | verify/base.py:405 `verify` | 物理 | 全質量の範囲で必ず倒れる場合だけ不合格。それ以外は未確定 |
| dynamic_stability | verify/base.py:410 `verify` | 情報 | 加速度の指定がないので判定しない |
| caster_contact | verify/base.py:415 `verify` | 情報 | 接地の公差は実物で確認 |
| line_sensor_height | verify/base.py:423 `verify` | 情報 | 適正距離の確認は実機 |
| build_volume | verify/base.py:432 `verify` | 必須 | 造形機の造形範囲 |
| build_volume | verify/base.py:435 `verify` | 必須 | 造形機の造形範囲 |
| max_size | verify/base.py:441 `verify` | 必須 | 指定の最大外形 |
| symmetry | verify/base.py:452 `verify` | 必須 | 左右対称を「厳密」にしたときだけ不合格にする |
| strength | verify/base.py:456 `verify` | 情報 | 解析していない |
| print_fit | verify/base.py:457 `verify` | 情報 | 試し刷りが必要 |
| breadboard_mount | verify/base.py:511 `_check_breadboard` | 物理 | 部品や印刷物が重なる・入らない・固定できない |
| header_fit | verify/base.py:515 `_check_breadboard` | 情報 | 穴位置は実物で確認 |
| competition_rules | verify/competition.py:35 `check` | 必須 | WRO 2026 の規定 |
| wro_start_size | verify/competition.py:51 `check` | 必須 | WRO 2026 の規定 |
| expanded_size | verify/competition.py:59 `check` | 必須 | WRO 2026 の規定 |
| wro_motor_count | verify/competition.py:65 `check` | 必須 | WRO 2026 の規定 |
| wro_weight | verify/competition.py:69 `check` | 必須 | WRO 2026 の規定 |
| cable_ports | verify/wiring.py:128 `check_routes` | 物理 | 配線の径と端子の大きさは仮値 |
| cable_route | verify/wiring.py:130 `check_routes` | 物理 | 配線の径と端子の大きさは仮値 |
| cable_clearance | verify/wiring.py:132 `check_routes` | 物理 | 配線の径と端子の大きさは仮値 |
| cable_bend | verify/wiring.py:135 `check_routes` | 物理 | 配線の径と端子の大きさは仮値 |
| cable_bend | verify/wiring.py:139 `check_routes` | 物理 | 配線の径と端子の大きさは仮値 |
| cable_fixation | verify/wiring.py:179 `_check_clips` | 物理 | 配線の径と端子の大きさは仮値 |
| cable_fixation | verify/wiring.py:182 `_check_clips` | 物理 | 配線の径と端子の大きさは仮値 |
