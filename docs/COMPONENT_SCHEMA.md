# 部品ライブラリと接続情報のデータ設計（Draft）

## 原則
1. 一意キーは `manufacturer + part_number + revision`。便宜上の「MPU6050」「ADS」「MOTION」だけで正確な寸法を確定しない。
2. **geometry**（外形）と **semantics**（軸、固定、電源、接続、組立）を分ける。
3. 数値には単位・根拠・公差・検証状態を持たせる。不明なら `null` とし、推測で埋めない。
4. ボードとモジュールを接続する「電気ネット」と、ねじ穴やラックの「機械コネクタ」を別種として保存。
5. 部品回転・配置変換に対してコネクタ座標と可動包絡も追従する。
6. STEP等の見た目の寸法と製造公差・穴の有効径は区別する。

## Component Record（概念スキーマ）
```yaml
component_id: vendor:part-number:revision
manufacturer: null
part_number: null
revision: null
category: controller | motor | wheel | servo | sensor | adc | battery | caster | breadboard | mechanical | cable | connector
source:
  document_url: null
  measurement_method: null
  checked_at: null
  confidence: unverified | datasheet | measured | prototype_verified
coordinate_system:
  origin: null
  axes: null
geometry:
  step_reference: null
  bounding_box_mm: null
  keep_out_volumes: []        # 回転/工具/コネクタ抜差し等の禁止領域
  insertion_sweep: null
mass_properties:
  mass_g: null
  center_of_mass_mm: null
mechanical_ports:
  - port_id: null
    type: shaft | mounting_plane | screw_pattern | lego_technic_pattern | linear_guide | gear_mesh
    pose: null
    hole_spec: null           # 例: 通し穴/タップ/インサート, 公差
    allowed_load: null
electrical_ports:
  - port_id: null
    type: power | ground | gpio | i2c | spi | uart | analog | pwm | encoder
    pin_name: null
    connector_id: null
    position: null
    voltage_range_v: null
    current_limit_a: null
    direction: null
kinematics:
  mode: null                  # fixed, positional_servo, continuous_servo, dc_motor 等
  angular_range_deg: null
  rated_torque: null
  speed_profile: null
wiring:
  bundle_count: null
  cable_outer_diameter_mm: null
  minimum_bend_radius_mm: null
  connector_clearance_mm: null
  moving_slack_requirement: null
assembly:
  fastening_access_volume: null
  disassembly_direction: null
  manufacturing_material: null
verification:
  geometry: UNKNOWN
  mechanical: UNKNOWN
  electrical: UNKNOWN
  motion: UNKNOWN
```
**上記は概念データ形状です。実装前にJSON Schema等で型・単位・enumを確定します。実部品の数値データはこの草案に入れていません。**

## ブレッドボード
- 製品ごとの穴の3D座標、穴サイズ、内部結線のグループ、端列、供給電源/許容電流、固定方法、モジュール挿入に必要な空間。
- 同じピンピッチでも、モジュールのピン方向、背面部品高さ、配線状態により挿入できない場合はFAIL。
- はんだ不要ブレッドボードの動的/振動環境への適否は別途評価。単なる挿入可能性を固定性の合格としない。

## モータとサーボ
- モータ: 出力軸位置/径/長、固定穴ピッチ/ねじ種、外形、エンコーダ端子、電源端子、線の引出方向、装着方向、回転包絡。
- サーボ: 位置制御か連続回転か、可動角、速度、トルク、動作電圧、ホーン形状、取付インターフェース、許容荷重。
- 誤ったアクチュエータ適用例: 角度制限サーボを回転無限のラック駆動へ接続する → FAIL。

## 拡張用穴
- M3貫通穴とタップ/インサート穴は異なる形状/製造ルール。
- LEGO Technic系穴は実物接続部品との遊び・ピッチ・製法公差で評価する。
- 穴パターンの設置候補は取付・ケーブル・高負荷領域・最小肉厚を確保した箇所のみ。

## 初期フィクスチャ
初期検証対象（部品識別情報は未登録）:
- MOTION 2350 Pro、DCモータ×2、62mmタイヤ×2、3S LiPo、ラインセンサ×4、MPU6050、ADS系モジュール、Geekservo系サーボ、ブレッドボード、MISUMIボールキャスター。
- 現時点の「62mm」「約170mm」「25mmピッチ」は計画条件であってメーカー部品寸法の確定値ではない。
