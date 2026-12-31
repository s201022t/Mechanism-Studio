// Japanese names of the part values, so that nothing shows as a code name.
export const PARAM_LABELS = {
  length_x: '長さX', length_y: '長さY', height: '高さ', width: '幅', outer_diameter: '外径', inner_diameter: '内径',
  offset: 'オフセット', hex_flats: '六角の二面幅', hex_depth: '六角の深さ', hex_seat_depth: '六角の座の深さ',
  hub_thickness: 'ハブ厚', body_diameter: '胴径', gear_length: 'ギヤ部の長さ', motor_length: 'モータ部の長さ',
  shaft_diameter: '軸径', shaft_length: '軸の突出', dflat_length: 'Dカット長さ', dflat_thickness: 'Dカット厚さ',
  boss_diameter: '根元ボス径', boss_length: '根元ボス長さ', mount_hole_spacing: '固定穴の間隔', mount_thread: '固定ネジM',
  mount_screw_depth: '固定ネジの深さ', connector_width: 'コネクタ幅', connector_height: 'コネクタ高さ',
  connector_depth: 'コネクタ奥行', board_x: '基板X', board_y: '基板Y', board_thickness: '基板厚',
  component_height: '部品面の高さ', underside_height: '裏面の高さ', hole_pitch_x: '穴ピッチX', hole_pitch_y: '穴ピッチY',
  hole_diameter: '穴径', hole_pattern_offset_x: '穴位置のずれX', hole_pattern_offset_y: '穴位置のずれY',
  thread_diameter: 'ネジ径', thread_length: 'ネジ長さ', ball_protrusion: 'ボールの出', ball_diameter: 'ボール径',
  load_rating: '耐荷重', sensing_height: '検出面の床からの高さ', pin_length: 'ピンの突出', hole_from_front: '穴の端からの距離',
  angle_range: '可動角', torque: 'トルク', speed: '速度', tab_hole_spacing: '取付耳の穴間隔', shaft_offset: '出力軸のずれ',
  mass: '質量', stall_torque: '停動トルク', no_load_speed: '無負荷回転数', plug_envelope_length: 'プラグの長さ',
  module_insertion_height: '差し込み高さ', hole_pitch: '穴の間隔', columns: '列数', flange_diameter: 'フランジ径',
  speed_s_per_60: '速度(秒/60°)',
};

export const describe = (library, text) => String(text).replace(/([a-z0-9][a-z0-9._-]*-[a-z0-9._-]+)\.([a-z0-9_]+)/g,
  (all, id, name) => (library[id] ? `${library[id].name} の${PARAM_LABELS[name] ?? name}` : all));
