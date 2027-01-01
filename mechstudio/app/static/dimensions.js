// Schematic drawings that show where each value of a part is measured from and to.
// They are diagrams, not the manufacturer's drawings: proportions follow the registered values.
import { PARAM_LABELS } from './labels.js';

const STATE = {
  measured: ['実測', '#1f7a4d'], prototype_verified: ['試作で確認', '#1f7a4d'], datasheet: ['公式資料', '#1d4f99'],
  drawing_reading: ['図面読取り', '#5a6b8c'], listing: ['公称(販売ページ)', '#8a6d1d'], user_reported: ['申告値', '#8a6d1d'],
  identity_candidate: ['同一品候補', '#8a6d1d'], derived: ['導出値(単独実測ではない)', '#7a4d9c'], planning: ['仮値', '#c0362c'],
  assumed: ['仮定', '#c0362c'], design_rule: ['設計規則', '#5a6b8c'], unknown: ['不明', '#888888'],
};
const UNIT = { mass: 'g', stall_torque: 'Nmm', torque: 'Nmm', no_load_speed: 'rpm', angle_range: 'deg', load_rating: 'N', columns: '列' };

// ---- one drawing per category ------------------------------------------------
// v(name, fallback): the value to draw with. Returns views; in each: shapes and
// dimensions [param, x0, y0, x1, y1, datum, tool]. Millimetres, y upwards.
const rect = (x, y, w, h, extra = {}) => ({ kind: 'rect', x, y, w, h, ...extra });
const circle = (x, y, r, extra = {}) => ({ kind: 'circle', x, y, r, ...extra });
const CALIPER = 'ノギス';

function boxViews(v) {
  const x = v('length_x', 40); const y = v('length_y', 25); const z = v('height', 12);
  return [
    { title: '上面図', shapes: [rect(0, 0, x, y)], dims: [
      ['length_x', 0, -5, x, -5, '左端面 → 右端面', CALIPER], ['length_y', x + 5, 0, x + 5, y, '手前端面 → 奥端面', CALIPER]] },
    { title: '側面図', shapes: [rect(0, 0, x, z)], dims: [
      ['length_x', 0, -5, x, -5, '左端面 → 右端面', CALIPER], ['height', x + 5, 0, x + 5, z, '底面 → 最も高い点', CALIPER]] },
  ];
}

const DRAW = {
  battery(v) {
    const views = boxViews(v); const x = v('length_x', 105); const z = v('height', 16);
    const plug = v('plug_envelope_length', 15);
    views[1].shapes.push(rect(x, z / 4, plug, z / 2, { dashed: true }));
    views[1].dims.push(['plug_envelope_length', x, z + 5, x + plug, z + 5, '本体の端面 → 挿したプラグの後端', '定規']);
    return views;
  },
  sensor(v) {
    const views = boxViews(v); const x = v('length_x', 20); const y = v('length_y', 15); const t = v('board_thickness', 1.6);
    const hole = v('hole_diameter', 3); const from = v('hole_from_front', y / 2); const pin = v('pin_length', 0);
    views[0].shapes.push(circle(x / 2, y - from, hole / 2));
    views[0].dims.push(['hole_diameter', x / 2 - hole / 2, y - from + hole, x / 2 + hole / 2, y - from + hole, '穴の内側の端 → 端', CALIPER],
      ['hole_from_front', -5, y - from, -5, y, '前の端面 → 穴の中心', CALIPER]);
    if (pin) { views[0].shapes.push(rect(x / 4, -pin, x / 2, pin)); views[0].dims.push(['pin_length', -5, -pin, -5, 0, '基板の後端 → ピン先', CALIPER]); }
    views[1].dims.push(['board_thickness', -5, 0, -5, t, '基板の下面 → 上面', CALIPER]);
    return views;
  },
  breadboard(v) {
    const views = boxViews(v); const x = v('length_x', 47); const y = v('length_y', 35); const z = v('height', 8.5);
    const pitch = v('hole_pitch', 2.54); const insert = v('module_insertion_height', 2.5);
    for (let i = 0; i < 2; i += 1) views[0].shapes.push(circle(x / 2 + i * pitch * 2, y / 2, 0.6));
    views[0].dims.push(['hole_pitch', x / 2, y / 2 + 4, x / 2 + pitch * 2, y / 2 + 4, '穴の中心 → 隣の穴の中心(図は2倍)', CALIPER]);
    views[1].shapes.push(rect(x / 4, z + insert, x / 2, 1.6, { dashed: true }));
    views[1].dims.push(['module_insertion_height', -5, z, -5, z + insert, '上面 → 差した基板の下面', CALIPER]);
    return views;
  },
  controller(v) {
    const x = v('board_x', 60); const y = v('board_y', 40); const t = v('board_thickness', 1.6);
    const up = v('component_height', 10); const under = v('underside_height', 3);
    const px = v('hole_pitch_x', x - 8); const py = v('hole_pitch_y', y - 8); const d = v('hole_diameter', 3);
    const ox = v('hole_pattern_offset_x', 0); const oy = v('hole_pattern_offset_y', 0);
    const cx = x / 2 + ox; const cy = y / 2 + oy;
    const holes = [-1, 1].flatMap((i) => [-1, 1].map((j) => circle(cx + i * px / 2, cy + j * py / 2, d / 2)));
    return [
      { title: '上面図', shapes: [rect(0, 0, x, y), ...holes, circle(x / 2, y / 2, 0.5)], dims: [
        ['board_x', 0, -6, x, -6, '基板の左端 → 右端', CALIPER], ['board_y', x + 6, 0, x + 6, y, '基板の手前端 → 奥端', CALIPER],
        ['hole_pitch_x', cx - px / 2, cy + py / 2 + 5, cx + px / 2, cy + py / 2 + 5, '穴の中心 → 穴の中心', CALIPER],
        ['hole_pitch_y', cx - px / 2 - 5, cy - py / 2, cx - px / 2 - 5, cy + py / 2, '穴の中心 → 穴の中心', CALIPER],
        ['hole_diameter', cx + px / 2 - d / 2, cy - py / 2 - 4, cx + px / 2 + d / 2, cy - py / 2 - 4, '穴の内径', CALIPER],
        ['hole_pattern_offset_x', x / 2, y / 2, cx, y / 2, '基板の中心 → 4穴の中心(横)', CALIPER],
        ['hole_pattern_offset_y', x / 2, y / 2, x / 2, cy, '基板の中心 → 4穴の中心(縦)', CALIPER]] },
      { title: '側面図', shapes: [rect(0, 0, x, t), rect(x * 0.1, t, x * 0.6, up), rect(x * 0.2, -under, x * 0.5, under)], dims: [
        ['board_x', 0, -under - 6, x, -under - 6, '基板の左端 → 右端', CALIPER], ['board_thickness', -5, 0, -5, t, '基板の下面 → 上面', CALIPER],
        ['component_height', x + 5, t, x + 5, t + up, '基板の上面 → 一番高い部品', CALIPER],
        ['underside_height', x + 5, -under, x + 5, 0, '基板の下面 → 一番低い突起', CALIPER]] },
    ];
  },
  motor(v) {
    const d = v('body_diameter', 25); const g = v('gear_length', 19); const m = v('motor_length', 37.5);
    const sd = v('shaft_diameter', 4); const sl = v('shaft_length', 12); const fl = v('dflat_length', 8); const ft = v('dflat_thickness', 3.5);
    const bd = v('boss_diameter', 7); const bl = v('boss_length', 2.5); const sp = v('mount_hole_spacing', 17);
    const th = v('mount_thread', 3); const depth = v('mount_screw_depth', 4); const off = v('shaft_offset', 0);
    const cw = v('connector_width', 12); const ch = v('connector_height', 6); const cd = v('connector_depth', 8);
    const face = m + g;
    return [
      { title: '側面図(右が出力軸)', shapes: [rect(0, -d / 2, m, d), rect(m, -d / 2, g, d), rect(face, off - bd / 2, bl, bd),
        rect(face, off - sd / 2, sl, sd), rect(face + sl - fl, off - sd / 2 + ft, fl, sd - ft, { dashed: true }),
        rect(0, d / 2, ch, cd, { dashed: true }), rect(face - depth, off + sp / 2 - th / 2, depth, th, { dashed: true })], dims: [
        ['motor_length', 0, -d / 2 - 5, m, -d / 2 - 5, 'モータ後端面 → ギヤ箱の合わせ目', CALIPER],
        ['gear_length', m, -d / 2 - 5, face, -d / 2 - 5, '合わせ目 → ギヤ箱の前面(取付面)', CALIPER],
        ['body_diameter', -cd - 5, -d / 2, -cd - 5, d / 2, '胴の外径', CALIPER],
        ['shaft_length', face, d / 2 + 5, face + sl, d / 2 + 5, '取付面 → 軸の先端', CALIPER],
        ['dflat_length', face + sl - fl, off + sd / 2 + 2, face + sl, off + sd / 2 + 2, '軸の先端 → 平面の終わり', CALIPER],
        ['boss_length', face, -bd / 2 - 3, face + bl, -bd / 2 - 3, '取付面 → 根元の段の先', CALIPER],
        ['connector_depth', -4, d / 2, -4, d / 2 + cd, '胴の外周 → プラグと線の一番外(固定2穴に直角の向き)', CALIPER],
        ['connector_height', 0, d / 2 + cd + 2, ch, d / 2 + cd + 2, '後端面 → プラグの前端(56.5 mmの内側)', CALIPER],
        ['mount_screw_depth', face - depth, off + sp / 2 + 4, face, off + sp / 2 + 4, '取付面 → ねじ穴の底', 'ノギスの深さ測定']] },
      { title: '前面図(取付面)', shapes: [circle(0, 0, d / 2), circle(0, off, bd / 2), circle(0, off, sd / 2),
        circle(0, off + sp / 2, th / 2), circle(0, off - sp / 2, th / 2), rect(d / 2, -cw / 2, cd, cw, { dashed: true })], dims: [
        ['mount_hole_spacing', -d / 2 - 4, off - sp / 2, -d / 2 - 4, off + sp / 2, 'ねじ穴の中心 → 中心', CALIPER],
        ['mount_thread', -th / 2, off + sp / 2 + th, th / 2, off + sp / 2 + th, 'ねじの呼び(M3 / M2.5)', 'ねじを当てて確認'],
        ['boss_diameter', -bd / 2, off - bd / 2 - 2, bd / 2, off - bd / 2 - 2, '根元の段の外径', CALIPER],
        ['shaft_diameter', -sd / 2, off + sd / 2 + 1.5, sd / 2, off + sd / 2 + 1.5, '軸の外径', CALIPER],
        ['dflat_thickness', d / 2 + 4, off - sd / 2, d / 2 + 4, off - sd / 2 + ft, '軸の平面 → 反対側', CALIPER],
        ['shaft_offset', d / 2 + 10, 3, d / 2 + 10, 3 + off, '胴の中心 → 軸の中心', CALIPER],
        ['connector_width', d / 2 + cd + 2, -cw / 2, d / 2 + cd + 2, cw / 2, 'プラグの幅(胴の接線方向)', CALIPER]] },
    ];
  },
  wheel(v) {
    const od = v('outer_diameter', 62); const id = v('inner_diameter', 42); const w = v('width', 24);
    const hex = v('hex_flats', 12); const hd = v('hex_depth', 5); const seat = v('hex_seat_depth', 5);
    const hub = v('hub_thickness', 3); const off = v('offset', 2);
    return [
      { title: '前面図', shapes: [circle(0, 0, od / 2), circle(0, 0, id / 2), { kind: 'hex', x: 0, y: 0, r: hex / Math.sqrt(3) }], dims: [
        ['outer_diameter', -od / 2 - 5, -od / 2, -od / 2 - 5, od / 2, 'タイヤの外径', CALIPER],
        ['inner_diameter', -id / 2, -od / 2 - 5, id / 2, -od / 2 - 5, 'タイヤの内側(リム)の径', CALIPER],
        ['hex_flats', -hex / 2, hex, hex / 2, hex, '六角穴の向かい合う面の間', CALIPER]] },
      { title: '断面図(左が内側)', shapes: [rect(0, -od / 2, w, od), rect(seat, -hex / 2, hd, hex, { dashed: true }),
        rect(seat + hd, -od / 4, hub, od / 2, { dashed: true })], dims: [
        ['width', 0, -od / 2 - 5, w, -od / 2 - 5, '内側の端面 → 外側の端面', CALIPER],
        ['hex_seat_depth', 0, od / 2 + 5, seat, od / 2 + 5, '内側の端面 → 六角穴の入口', 'ノギスの深さ測定'],
        ['hex_depth', seat, od / 2 + 12, seat + hd, od / 2 + 12, '六角穴の入口 → 底', 'ノギスの深さ測定'],
        ['hub_thickness', seat + hd, od / 2 + 19, seat + hd + hub, od / 2 + 19, '六角穴の底 → ハブの外面', CALIPER],
        ['offset', w / 2, -od / 4 - 4, w / 2 + off, -od / 4 - 4, '幅の中心 → ホイール座面', CALIPER]] },
    ];
  },
  caster(v) {
    const h = v('height', 10.8); const body = v('body_diameter', 15); const td = v('thread_diameter', 8);
    const tl = v('thread_length', 10); const ball = v('ball_diameter', 8); const out = v('ball_protrusion', 2.5);
    const flats = v('hex_flats', 13);
    return [
      { title: '側面図', shapes: [rect(-body / 2, out, body, h - out), rect(-td / 2, h, td, tl), circle(0, ball / 2, ball / 2)], dims: [
        ['height', body / 2 + 5, 0, body / 2 + 5, h, 'ボールの接地点 → 取付面', CALIPER],
        ['thread_length', body / 2 + 5, h, body / 2 + 5, h + tl, '取付面 → ねじの先', CALIPER],
        ['thread_diameter', -td / 2, h + tl + 3, td / 2, h + tl + 3, 'ねじの外径', CALIPER],
        ['ball_protrusion', -body / 2 - 5, 0, -body / 2 - 5, out, '接地点 → 本体の下面', CALIPER],
        ['ball_diameter', -ball / 2, -4, ball / 2, -4, 'ボールの径', CALIPER],
        ['body_diameter', -body / 2, -10, body / 2, -10, '本体の一番太い径', CALIPER]] },
      { title: '底面図', shapes: [circle(0, 0, body / 2), { kind: 'hex', x: 0, y: 0, r: flats / Math.sqrt(3) }], dims: [
        ['hex_flats', -flats / 2, -body / 2 - 4, flats / 2, -body / 2 - 4, '六角の向かい合う面の間(スパナ幅)', CALIPER]] },
    ];
  },
  servo(v) {
    const views = boxViews(v); const x = v('length_x', 23); const y = v('length_y', 12.2); const z = v('height', 28.5);
    const tab = v('tab_hole_spacing', 28); const off = v('shaft_offset', 6);
    views[0].shapes.push(circle(x / 2 + off, y / 2, 2), circle(x / 2 - tab / 2, y / 2, 1), circle(x / 2 + tab / 2, y / 2, 1));
    views[0].dims.push(['shaft_offset', x / 2, y / 2 + 4, x / 2 + off, y / 2 + 4, '本体の中心 → 出力軸の中心', CALIPER],
      ['tab_hole_spacing', x / 2 - tab / 2, y + 5, x / 2 + tab / 2, y + 5, '取付穴の中心 → 中心', CALIPER]);
    views[1].shapes.push(rect(x / 2 - tab / 2 - 3, z * 0.65, tab + 6, 2, { dashed: true }));
    return views;
  },
  mechanical(v) {
    const d = v('flange_diameter', 0);
    return d ? [{ title: '前面図', shapes: [circle(0, 0, d / 2)], dims: [['flange_diameter', -d / 2, -d / 2 - 4, d / 2, -d / 2 - 4, 'フランジの外径', CALIPER]] }] : boxViews(v);
  },
  printer(v) {
    const x = v('build_x', 180); const y = v('build_y', 180); const z = v('build_z', 180);
    return [
      { title: '上面図', shapes: [rect(0, 0, x, y)], dims: [['build_x', 0, -10, x, -10, '造形できる左端 → 右端', 'メーカー仕様'], ['build_y', x + 10, 0, x + 10, y, '手前 → 奥', 'メーカー仕様']] },
      { title: '側面図', shapes: [rect(0, 0, x, z)], dims: [['build_z', x + 10, 0, x + 10, z, '造形板 → 最高点', 'メーカー仕様']] },
    ];
  },
};
DRAW.adc = DRAW.sensor;

// values with no length to point at, and how they are obtained
export const NOT_DRAWN = {
  mass: 'はかりで全体を量る(配線・プラグを含めたかをメモ)', stall_torque: '軸を止めて力を量る(資料優先)',
  torque: '資料の値。電圧も記録', no_load_speed: '資料の値', speed: '資料の値', speed_s_per_60: '資料の値',
  angle_range: '分度器で端から端まで', load_rating: '資料の値', columns: '穴の列を数える',
  sensing_height: '光学面から床までの距離(設計値)', sensing_distance_min: '資料の値', sensing_distance_max: '資料の値',
};

export function viewsFor(category, params) {
  const v = (name, fallback) => (params[name]?.value ?? fallback);
  return (DRAW[category] ?? boxViews)(v);
}

const NS = 'http://www.w3.org/2000/svg';
const svg = (tag, attrs, text) => {
  const node = document.createElementNS(NS, tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  if (text !== undefined) node.textContent = text;
  return node;
};

// numbers on the drawing instead of names, so that close dimensions stay readable
function drawView(view, params, numbers) {
  const points = [];
  for (const s of view.shapes) {
    if (s.kind === 'rect') points.push([s.x, s.y], [s.x + s.w, s.y + s.h]);
    else points.push([s.x - s.r, s.y - s.r], [s.x + s.r, s.y + s.r]);
  }
  const dims = view.dims.filter(([name]) => name in params);
  for (const [, x0, y0, x1, y1] of dims) points.push([x0, y0], [x1, y1]);
  const xs = points.map((p) => p[0]); const ys = points.map((p) => p[1]);
  const pad = Math.max(8, (Math.max(...xs) - Math.min(...xs)) * 0.12);
  const box = [Math.min(...xs) - pad, -Math.max(...ys) - pad, Math.max(...xs) - Math.min(...xs) + 2 * pad, Math.max(...ys) - Math.min(...ys) + 2 * pad];
  const size = Math.max(box[2], box[3]);
  const root = svg('svg', { viewBox: box.join(' '), class: 'dimview', role: 'img', 'aria-label': `${view.title}(模式図)` });
  const line = { stroke: '#333', 'stroke-width': size / 260, fill: 'none' };
  for (const s of view.shapes) {
    const attrs = { ...line, ...(s.dashed ? { 'stroke-dasharray': `${size / 60} ${size / 90}` } : {}) };
    if (s.kind === 'rect') root.append(svg('rect', { x: s.x, y: -(s.y + s.h), width: s.w, height: s.h, ...attrs }));
    else if (s.kind === 'circle') root.append(svg('circle', { cx: s.x, cy: -s.y, r: s.r, ...attrs }));
    else root.append(svg('polygon', { points: [0, 1, 2, 3, 4, 5].map((i) => `${s.x + s.r * Math.cos(Math.PI / 6 + i * Math.PI / 3)},${-(s.y + s.r * Math.sin(Math.PI / 6 + i * Math.PI / 3))}`).join(' '), ...attrs }));
  }
  for (const [name, x0, y0, x1, y1] of dims) {
    const p = params[name];
    const colour = (STATE[p.confidence] ?? STATE.unknown)[1];
    const group = svg('g', { class: 'dim', 'data-param': name, stroke: colour, fill: colour });
    const length = Math.hypot(x1 - x0, y1 - y0) || 1;
    const [tx, ty] = [-(y1 - y0) / length * size / 60, (x1 - x0) / length * size / 60];
    group.append(svg('line', { x1: x0, y1: -y0, x2: x1, y2: -y1, 'stroke-width': size / 300 }),
      ...[[x0, y0], [x1, y1]].map(([x, y]) => svg('line', { x1: x - tx, y1: -(y - ty), x2: x + tx, y2: -(y + ty), 'stroke-width': size / 220 })),
      svg('text', { x: (x0 + x1) / 2, y: -(y0 + y1) / 2 - size / 90, 'font-size': size / 20, 'text-anchor': 'middle', stroke: 'none' },
        `${numbers[name]}: ${p.value ?? '?'}`));
    root.append(group);
  }
  return root;
}

// The drawing of a part and, for every value, where it is measured and how well it is known.
export function drawing(el, category, params) {
  const views = viewsFor(category, params);
  const where = {};
  for (const view of views) for (const [name, , , , , datum, tool] of view.dims) where[name] ??= [view.title, datum, tool];
  const numbers = Object.fromEntries(Object.keys(params).map((name, i) => [name, i + 1]));
  const rows = Object.entries(params).map(([name, p]) => {
    const [state, colour] = STATE[p.confidence] ?? STATE.unknown;
    const [title, datum, tool] = where[name] ?? ['-', '図に寸法線なし', NOT_DRAWN[name] ?? '資料を確認'];
    const row = el('tr', {}, el('td', { textContent: `${numbers[name]}. ${PARAM_LABELS[name] ?? name}` }),
      el('td', { textContent: p.value == null ? '未登録' : `${p.value} ${p.unit ?? UNIT[name] ?? 'mm'}` }),
      el('td', { textContent: `${title} ${datum}` }), el('td', { textContent: tool }),
      el('td', { textContent: state }), el('td', { textContent: p.source || '-' }));
    row.dataset.param = name;
    row.cells[4].style.color = colour;
    return row;
  });
  const head = el('tr', {}, ...['項目', '値', '図と基準(始点 → 終点)', '測り方', '状態', '出典'].map((t) => el('th', { textContent: t })));
  const node = el('div', { className: 'drawing' },
    el('p', { className: 'note', textContent: '模式図です(メーカー図ではありません)。点線は部品の内側か相手側。数値の欄を選ぶと該当の寸法線が太くなります。' }),
    el('div', { className: 'dimviews' }, ...views.map((view) => el('figure', {}, el('figcaption', { textContent: view.title }), drawView(view, params, numbers)))),
    el('table', {}, head, ...rows));
  node.highlight = (name) => node.querySelectorAll('[data-param]').forEach((n) => n.classList.toggle('on', n.dataset.param === name));
  return node;
}
