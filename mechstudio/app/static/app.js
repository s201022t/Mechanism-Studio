import * as THREE from 'three';
import { OrbitControls } from './vendor/OrbitControls.js';
import { initLibrary } from './library.js';
import { initImprove } from './improve.js';
import { initTools } from './tools.js';
import { PARAM_LABELS, describe } from './labels.js';

const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
};
const api = async (path, body) => {
  const options = body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {};
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || response.statusText);
  return data;
};

// ---- 3D view: renders only when something changes ------------------------
const canvas = $('canvas');
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: 'low-power' });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.5));
const scene = new THREE.Scene();
scene.background = new THREE.Color('#eef0f3');
const camera = new THREE.OrthographicCamera(-200, 200, 200, -200, -2000, 4000);
camera.up.set(0, 0, 1);
const controls = new OrbitControls(camera, canvas);
scene.add(new THREE.HemisphereLight(0xffffff, 0x555566, 2.2));
const sun = new THREE.DirectionalLight(0xffffff, 1.4);
sun.position.set(1, -1.5, 2);
scene.add(sun);
const grid = new THREE.GridHelper(400, 40, 0xc4c8ce, 0xdadde2);
grid.rotation.x = Math.PI / 2;
scene.add(grid);
const model = new THREE.Group();
scene.add(model);

let tools = null;
let queued = false;
function render() {
  if (queued) return;
  queued = true;
  requestAnimationFrame(() => { queued = false; renderer.render(scene, camera); });
}
controls.addEventListener('change', render);
let half = 160;
function resize() {
  const { clientWidth: w, clientHeight: h } = $('view');
  if (!w || !h) return;
  renderer.setSize(w, h, false);
  const aspect = w / h;
  Object.assign(camera, { left: -half * aspect, right: half * aspect, top: half, bottom: -half });
  camera.updateProjectionMatrix();
  render();
}
new ResizeObserver(resize).observe($('view'));

const VIEWS = { iso: [1, -1.2, 0.9], top: [0, -0.001, 1], front: [0, 1, 0], right: [1, 0, 0] };
function setView(name) {
  const box = new THREE.Box3().setFromObject(model);
  const centre = box.isEmpty() ? new THREE.Vector3() : box.getCenter(new THREE.Vector3());
  const { clientWidth: w, clientHeight: h } = $('view');
  // fit the bounding sphere into the narrower side of the viewport
  if (!box.isEmpty()) half = box.getSize(new THREE.Vector3()).length() * 0.52 / Math.min(1, w / h || 1);
  controls.target.copy(centre);
  camera.position.copy(centre).add(new THREE.Vector3(...VIEWS[name]).normalize().multiplyScalar(800));
  camera.zoom = 1;
  controls.update();
  resize();
}
$('cube').addEventListener('click', (e) => e.target.dataset.view && setView(e.target.dataset.view));

const meshCache = new Map();
const hidden = new Set(['重心・支持範囲']);
const hiddenParts = new Set();

// one line per part: show or hide it, and click the name to highlight it
function partTree(group) {
  const items = model.children.filter((m) => m.userData.group === group).map((mesh) => {
    const box = el('input', { type: 'checkbox', checked: !hiddenParts.has(mesh.name) });
    box.onchange = () => {
      box.checked ? hiddenParts.delete(mesh.name) : hiddenParts.add(mesh.name);
      mesh.visible = box.checked && !hidden.has(group);
      render();
    };
    const name = el('button', { className: 'link', textContent: mesh.name, title: mesh.name });
    name.onclick = () => {
      const on = mesh.material.emissive.getHex() === 0;
      model.children.forEach((m) => m.material.emissive.setHex(0));
      mesh.material.emissive.setHex(on ? 0x1d4f99 : 0);
      render();
    };
    return el('div', { className: 'row' }, name, box);
  });
  return el('details', {}, el('summary', { textContent: `${items.length}点` }), ...items);
}

function showMesh(data) {
  for (const child of [...model.children]) { child.geometry.dispose(); child.material.dispose(); model.remove(child); }
  for (const item of data.items) {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.Float32BufferAttribute(item.positions, 3));
    geometry.setIndex(item.indices);
    const flat = geometry.toNonIndexed();
    geometry.dispose();
    flat.computeVertexNormals();
    const material = new THREE.MeshLambertMaterial({ color: item.color, transparent: item.group === 'component', opacity: item.group === 'component' ? 0.85 : 1 });
    const mesh = new THREE.Mesh(flat, material);
    mesh.name = item.name;
    mesh.userData.group = item.group === 'printed' ? '印刷部品' : item.group === 'stability' ? '重心・支持範囲' : (item.name.startsWith('tire') ? 'タイヤ' : '購入部品');
    mesh.visible = !hidden.has(mesh.userData.group) && !hiddenParts.has(mesh.name);
    mesh.userData.motion = item.motion;
    mesh.userData.explode = item.explode;
    model.add(mesh);
  }
  $('visibility').replaceChildren(...[...new Set(model.children.map((m) => m.userData.group))].map((group) => {
    const box = el('input', { type: 'checkbox', checked: !hidden.has(group) });
    box.onchange = () => {
      box.checked ? hidden.delete(group) : hidden.add(group);
      model.children.forEach((m) => { if (m.userData.group === group) m.visible = box.checked && !hiddenParts.has(m.name); });
      render();
    };
    return el('div', {}, el('label', { className: 'row' }, el('span', { textContent: group }), box), partTree(group));
  }));
  tools.shown();
  // the floor grid sits under the lowest point of whatever is shown
  if (model.children.length) grid.position.z = new THREE.Box3().setFromObject(model).min.z;
  setView('iso');
}

tools = initTools({ THREE, renderer, scene, camera, controls, model, canvas, render });

// ---- ways of building and the owner's opinion of them ----------------------
const FAMILY = { plate: '板に配置(従来)', 'stack-box': '中央積層・箱型', 'stack-beam': '中央積層・横梁' };
const REASON = {
  plate: '部品を板と上段に並べる',
  'stack-box': '側壁とタイヤカバーが一体、上面は1枚',
  'stack-beam': '側壁とタイヤカバーが一体、上面は前後の横梁',
};
const PACK = { ahead: '電池はモータの前に横置き', top: '電池は上面', behind: '電池はモータの後ろに横置き', edge: '電池は左右モータの間に立てる(前寄り)', edge_mid: '電池は左右モータの間に立てる(中央)', rear: '電池は左右モータの間(後ろ寄り)', front: '電池は左右モータの間(前寄り)' };
const SEAT = { top: '制御基板は上面', rear: '制御基板はモータの後ろに立てる', front: '制御基板はモータの前に立てる' };
const reasonOf = (r) => (r.layout.frame ? `${SEAT[r.layout.controller ?? 'top']}、${PACK[r.layout.battery]}、${REASON[familyOf(r)]}` : REASON.plate);
const familyOf = (r) => (r.layout.frame ? `stack-${r.layout.frame}` : 'plate');
let useRatings = true;

// ---- project form ---------------------------------------------------------
let library = {};
let request = null;
let competitions = {};

const CONDITIONS = {
  track_mm: 'トレッド mm', line_sensor_pitch_mm: 'センサ間隔 mm', wheel_cover: 'タイヤカバー',
  extension_grid: '拡張穴', lightening: '肉抜き', stroke_mm: 'ストローク mm', lift_mm: '昇降量 mm', load_n: '必要荷重 N', module_mm: '歯車モジュール', teeth: 'ピニオン歯数',
};

function numberInput(value, onChange, step = 'any') {
  const input = el('input', { type: 'number', step, min: 0, value: value ?? '' });
  input.onchange = () => onChange(input.value === '' ? undefined : Number(input.value));
  return input;
}

// The thing to be handled: shapes the gripper jaws and opening, or the tray of a lift.
function objectRows(owner) {
  const shape = el('select', {}, ...[['box', '箱'], ['cylinder', '円柱(立てて置く)']].map(([v, t]) => el('option', { value: v, textContent: t })));
  shape.value = owner.object?.shape ?? 'box';
  shape.onchange = () => { (owner.object ??= {}).shape = shape.value; };
  const rows = [el('label', { className: 'row' }, el('span', { textContent: '対象物の形' }), shape)];
  for (const [key, label] of [['width_mm', '対象物の幅 mm'], ['depth_mm', '対象物の奥行 mm'], ['height_mm', '対象物の高さ mm'], ['mass_g', '対象物の質量 g']]) {
    rows.push(el('label', { className: 'row' }, el('span', { textContent: label }), numberInput(owner.object?.[key], (v) => {
      owner.object ??= {};
      if (v === undefined) delete owner.object[key]; else owner.object[key] = v;
      if (!Object.keys(owner.object).length) delete owner.object;
    })));
  }
  return rows;
}

function renderForm() {
  $('parts').replaceChildren(...(request.components || [{ id: request.servo, count: 1, fixed: true }]).map((entry) => {
    const name = library[entry.id]?.name ?? entry.id;
    const input = numberInput(entry.count, (v) => { entry.count = v; }, 1);
    input.title = '0にすると、その部品は設計に含めません';
    input.disabled = !!entry.fixed;
    const row = el('label', { className: 'row', title: name }, el('span', { textContent: name }), input);
    if (entry.added) {
      const remove = el('button', { textContent: '×', title: '設計から外す' });
      remove.onclick = (event) => { event.preventDefault(); request.components.splice(request.components.indexOf(entry), 1); renderForm(); };
      row.append(remove);
    }
    return row;
  }));
  const rows = Object.entries(CONDITIONS).filter(([key]) => key in request).map(([key, label]) => {
    let input;
    if (typeof request[key] === 'boolean') {
      input = el('input', { type: 'checkbox', checked: request[key] });
      input.onchange = () => { request[key] = input.checked; };
    } else {
      input = numberInput(request[key], (v) => { if (v === undefined) delete request[key]; else request[key] = v; });
      if (key === 'stroke_mm' && request.mechanism === 'gripper') input.placeholder = '対象物から自動';
    }
    return el('label', { className: 'row' }, el('span', { textContent: label }), input);
  });
  if (request.kind === 'base') {
    const rule = el('select', {}, el('option', { value: '', textContent: '指定なし' }),
      ...Object.values(competitions).flatMap((c) => Object.entries(c.age_groups).map(([key, group]) => el('option', { value: `${c.id}/${key}`, textContent: `${c.name} ${group.name}` }))));
    rule.value = request.competition ?? '';
    rule.onchange = () => { if (rule.value) request.competition = rule.value; else delete request.competition; };
    rows.push(el('label', { className: 'row', title: '開始時 250×250×250mm などの公式規定を検査します' }, el('span', { textContent: '大会規定' }), rule));
    const plug = el('input', { type: 'checkbox', checked: request.breadboard_mount !== false });
    plug.onchange = () => { if (plug.checked) delete request.breadboard_mount; else request.breadboard_mount = false; };
    rows.push(el('label', { className: 'row' }, el('span', { textContent: '小基板をブレッドボードに載せる' }), plug));
    request.architecture ??= 'auto';
    const frameKind = el('select', {}, ...[['auto', '自動(両方を比べる)'], ['stack', '中央積層の立体骨格'], ['plate', '板に配置(従来)']]
      .map(([v, t]) => el('option', { value: v, textContent: t })));
    frameKind.value = request.architecture;
    frameKind.onchange = () => { request.architecture = frameKind.value; };
    rows.push(el('label', { className: 'row', title: '中央積層はキャスター2個のベース単体に対応します。アーム付きは板の配置で生成します' },
      el('span', { textContent: '骨格方式' }), frameKind));
    const liked = el('input', { type: 'checkbox', checked: useRatings });
    liked.onchange = () => { useRatings = liked.checked; };
    rows.push(el('label', { className: 'row', title: '検査に合格した候補の順番だけが変わります' }, el('span', { textContent: '自分の評価を順位に反映' }), liked));
    const priority = el('select', {}, ...[['size', '小型(短さ)優先'], ['parts', '部品数の少なさ優先']].map(([v, t]) => el('option', { value: v, textContent: t })));
    priority.value = request.priority ?? 'size';
    priority.onchange = () => { request.priority = priority.value; };
    rows.push(el('label', { className: 'row' }, el('span', { textContent: '優先' }), priority));
    const all = el('input', { type: 'checkbox', checked: request.search === 'exhaustive', title: '最良になり得ない配置も生成して比較候補を増やします(時間がかかります)' });
    all.onchange = () => { if (all.checked) request.search = 'exhaustive'; else delete request.search; };
    rows.push(el('label', { className: 'row', title: all.title }, el('span', { textContent: '全配置を調べる' }), all));
    const select = el('select', {}, ...[['preferred', '対称優先'], ['strict', '完全対称'], ['free', '自由']].map(([v, t]) => el('option', { value: v, textContent: t })));
    select.value = request.symmetry;
    select.onchange = () => { request.symmetry = select.value; };
    rows.push(el('label', { className: 'row' }, el('span', { textContent: '左右対称' }), select));
    const holes = el('select', {}, ...[['lego', 'LEGO互換 φ5 / 8mm'], ['m3', 'M3 φ3.4 / 8mm']].map(([v, t]) => el('option', { value: v, textContent: t })));
    holes.value = request.extension_standard ?? 'lego';
    holes.onchange = () => { request.extension_standard = holes.value; };
    rows.push(el('label', { className: 'row' }, el('span', { textContent: '拡張穴の規格' }), holes));
    const height = numberInput(request.sensor_ground_height_mm, (v) => {
      if (v === undefined) delete request.sensor_ground_height_mm; else request.sensor_ground_height_mm = v;
    });
    height.placeholder = '板の直下';
    rows.push(el('label', { className: 'row' }, el('span', { textContent: 'センサ下面の高さ mm' }), height));
  }
  if (request.arm) {                       // the mechanism mounted on this base
    const arm = request.arm;
    const kind = el('select', {}, ...[['gripper', 'グリッパー'], ['slider', 'スライダー'], ['rack', 'ラック伸縮'], ['lift', '昇降リンク'], ['pick', '掴んで持ち上げる(サーボ2個)']]
      .map(([v, t]) => el('option', { value: v, textContent: t })));
    kind.value = arm.mechanism;
    kind.onchange = () => {
      arm.mechanism = kind.value;
      if (kind.value === 'lift') arm.lift_mm ??= 40;
      else if (kind.value === 'pick') { arm.lift_mm ??= 30; delete arm.stroke_mm; arm.object ??= { width_mm: 20, depth_mm: 20, height_mm: 30 }; }
      else arm.stroke_mm ??= 20;
      renderForm();
    };
    rows.push(el('label', { className: 'row' }, el('span', { textContent: 'アーム' }), kind));
    const travel = ['lift', 'pick'].includes(arm.mechanism) ? 'lift_mm' : 'stroke_mm';
    for (const key of [travel, 'load_n']) {
      const input = numberInput(arm[key], (v) => { if (v === undefined) delete arm[key]; else arm[key] = v; });
      if (key === 'stroke_mm' && arm.mechanism === 'gripper') input.placeholder = '対象物から自動';
      rows.push(el('label', { className: 'row' }, el('span', { textContent: CONDITIONS[key] }), input));
    }
    rows.push(...objectRows(arm));
  }
  if (request.kind === 'arm' && ['gripper', 'lift', 'pick'].includes(request.mechanism)) rows.push(...objectRows(request));
  $('conditions').replaceChildren(...rows);
  renderOverrides();
}

// Every unverified or unknown number of the selected parts can be filled in.
function renderOverrides(missing = []) {
  const ids = request.components ? request.components.map((c) => c.id) : [request.servo];
  if (request.arm) ids.push(request.arm.servo);
  request.overrides ??= {};
  const rows = [];
  for (const id of ids) {
    for (const [name, value] of Object.entries(library[id]?.params ?? {})) {
      if (['datasheet', 'measured', 'prototype_verified'].includes(value.confidence)) continue;
      const key = `${id}.${name}`;
      const current = request.overrides[key];
      const number = typeof current === 'object' ? current.value : current;
      const measured = el('select', { title: 'どう得た値か' }, ...['仮値', 'ノギスで実測', '定規で実測', 'はかりで実測']
        .map((t) => el('option', { value: t === '仮値' ? '' : t, textContent: t })));
      measured.value = current?.confidence === 'measured' ? (current.tool ?? 'ノギスで実測') : '';
      const input = numberInput(number ?? value.value, () => {});
      const store = () => {
        if (input.value === '') delete request.overrides[key];
        else request.overrides[key] = measured.value
          ? { value: Number(input.value), confidence: 'measured', tool: measured.value, source: `UIで入力: ${measured.value}` }
          : Number(input.value);
      };
      input.onchange = store;
      measured.onchange = store;
      const label = el('span', { textContent: PARAM_LABELS[name] ?? name, title: `${key}(現在の根拠: ${value.confidence})` });
      if (missing.includes(key)) label.style.color = '#c0362c';
      if (!rows.some((r) => r.dataset.part === id)) {
        const head = el('h3', { textContent: library[id].name });
        head.dataset.part = id;
        rows.push(head);
      }
      const row = el('div', { className: 'row' }, label, input, measured);
      row.dataset.part = id;
      rows.push(row);
    }
  }
  $('overrides').replaceChildren(el('p', { textContent: '右の欄で測り方を選んだ値だけを実測として扱います。仮値のままは未確定です。測る位置は部品ライブラリの寸法図で確認できます。' }), ...rows);
  if (missing.length) $('overrides').parentElement.open = true;
}

// ---- rating -----------------------------------------------------------------
const CRITERIA = [['placement', '配置'], ['size', '小ささ'], ['frame', '骨格'], ['assembly', '組立・整備'], ['expansion', '拡張'], ['appeal', '使いたさ']];
function renderRating() {
  const result = state?.results.find((r) => r.key === selected);
  $('rating').hidden = !result || state.request?.kind !== 'base';
  if ($('rating').hidden) return;
  const scores = {};
  const rows = CRITERIA.map(([key, label]) => {
    const pick = el('select', { name: key }, el('option', { value: '', textContent: '未評価' }),
      ...[1, 2, 3, 4, 5].map((n) => el('option', { value: n, textContent: n })));
    pick.onchange = () => { if (pick.value) scores[key] = Number(pick.value); else delete scores[key]; };
    return el('label', { className: 'row' }, el('span', { textContent: label }), pick);
  });
  const comment = el('textarea', { rows: 3, placeholder: '良い点・直してほしい点' });
  const note = el('p', { className: 'note', role: 'status' });
  const save = el('button', { textContent: '評価を保存' });
  save.onclick = async () => {
    try {
      renderer.render(scene, camera);                 // the picture must be taken in the same turn
      const image = canvas.toDataURL('image/png');
      await api('/api/ratings', { job: jobId, key: result.key, scores, comment: comment.value, image });
      note.textContent = '保存しました。次の「開始」から順位に反映します。';
    } catch (error) { note.textContent = error.message; }
  };
  const out = el('a', { textContent: '保存した評価を開く(JSON)', href: '/api/ratings', target: '_blank' });
  $('rating-body').replaceChildren(el('p', { className: 'note', textContent: `${FAMILY[familyOf(result)]} / 1=悪い 5=良い` }),
    ...rows, comment, save, note, out);
}

// ---- jobs -----------------------------------------------------------------
let jobId = null;
let state = null;
let selected = null;
let timer = null;
let listSignature = '';
let picked = false;               // until the user picks one, the view follows the best candidate

const STATUS_TEXT = { starting: '起動中', running: '探索中', paused: '一時停止', stopped: '停止', completed: '完了', time_limit: '時間上限', stopping: '停止処理中', needs_input: '入力が必要', error: 'エラー' };

function badge(text, kind) {
  $('approval').textContent = text;
  $('approval').className = `badge ${kind}`;
}

// as search.liking: the family counts in full, the board and pack positions half
const liking = (r) => {
  const liked = state.request?.preferences ?? {};
  const rated = liked[familyOf(r)];
  const placed = (r.layout.frame ? [`seat=${r.layout.controller ?? 'top'}`, `pack=${r.layout.battery}`] : [])
    .filter((key) => liked[key] !== undefined).map((key) => liked[key] - 3);
  return (rated === undefined ? 0 : 3 * (rated - 3))
    + (placed.length ? 1.5 * placed.reduce((a, b) => a + b, 0) / placed.length : 0);
};
const rank = (r) => {
  const margin = r.metrics.stability?.margin_mm;
  const slack = Math.min(3, ...Object.values(r.metrics.stability?.tip_limit_ms2 ?? {}));
  const shaky = margin === undefined ? 0 : Math.min(90, Math.max(0, 10 - margin) + (margin < 0 ? 30 : 0) + 5 * (3 - slack));
  const tall = 0.3 * Math.max(0, r.metrics.size_mm[2] - 70);
  const size = [r.metrics.size_mm[1] - liking(r) + shaky + tall, r.metrics.part_count];
  return [r.report.geometric_fail_count, ...(state.request?.priority === 'parts' ? size.reverse() : size), r.metrics.unsupported_mm ?? 0, r.metrics.printed_volume_cm3];
};

// side by side numbers of the listed candidates; a row selects its candidate
const PLACE = { front: '前', rear: '後', deck: '上段', ahead: '前方', behind: '後方', edge: '中央立て', edge_mid: '中央立て(中)' };
function renderComparison(shown) {
  const columns = [
    ['案', (r, i) => i + 1], ['骨格', (r) => FAMILY[familyOf(r)]], ['長さ', (r) => r.metrics.size_mm[1]], ['高さ', (r) => r.metrics.size_mm[2]],
    ['点数', (r) => r.metrics.part_count], ['cm³', (r) => r.metrics.printed_volume_cm3],
    ['転倒余裕', (r) => (r.metrics.stability ? Math.round(r.metrics.stability.margin_mm) : '-')],
    ['駆動輪荷重%', (r) => { const s = r.metrics.stability; const d = s?.drive_load_adjusted ?? s?.drive_load;
      return d ? d.map((v) => Math.round(v * 100)).join('〜') : '-'; }],
    ['配線', (r) => (r.metrics.cable_length_mm ? Math.round(r.metrics.cable_length_mm) : '-')],
    ['浮き', (r) => (r.metrics.unsupported_mm === undefined ? '-' : Math.round(r.metrics.unsupported_mm))],
    ['基板/電池', (r) => (r.layout.battery ? `${PLACE[r.layout.controller ?? 'deck']}/${PLACE[r.layout.battery]}` : '-')],
  ];
  $('compare').hidden = shown.length < 2;
  $('compare-table').replaceChildren(el('table', {}, el('tr', {}, ...columns.map(([title]) => el('th', { textContent: title }))),
    ...shown.map((r, i) => {
      const row = el('tr', { className: r.key === selected ? 'selected' : '' }, ...columns.map(([, value]) => el('td', { textContent: value(r, i) })));
      row.onclick = () => { picked = true; select(r.key); };
      return row;
    })));
}

function renderCandidates() {
  // candidates with a failed check stay in the job record but are never offered
  const usable = state.results.filter((r) => r.status === 'ok' && !r.duplicate_of && !r.report.geometric_fail_count)
    .sort((a, b) => rank(a).reduce((d, v, i) => d || v - rank(b)[i], 0));
  const excluded = state.results.filter((r) => r.status === 'rejected' || (r.status === 'ok' && r.report.geometric_fail_count)).length;
  // the best of each way of building first, so that the first cards are alternatives, not near copies
  const first = usable.filter((r, i) => usable.findIndex((o) => familyOf(o) === familyOf(r)) === i);
  usable.splice(0, usable.length, ...first, ...usable.filter((r) => !first.includes(r)));
  const signature = usable.map((r) => r.key).join() + selected + excluded;
  if (signature === listSignature) return;
  listSignature = signature;
  renderComparison(usable.slice(0, 8));
  $('candidates').replaceChildren(...usable.slice(0, 8).map((r, i) => {
    const fails = r.report.geometric_fail_count;
    const button = el('button', { className: `candidate${r.key === selected ? ' selected' : ''}` },
      `案${i + 1}: ${r.metrics.size_mm.join(' × ')} mm`,
      el('small', { textContent: `${FAMILY[familyOf(r)]} — ${reasonOf(r)}` }),
      ...(r.metrics.stability ? [el('small', { textContent: `転倒余裕(最悪) ${r.metrics.stability.margin_mm} mm / 質量 ${r.metrics.stability.mass_g.join('〜')} g(概算)` })] : []),
      el('small', { textContent: `${fails ? `不合格 ${fails}件` : '形状検査の不合格なし'} / 未確定 ${r.report.summary.UNKNOWN}件 / 印刷 ${r.metrics.part_count}点 ${r.metrics.printed_volume_cm3} cm³` }));
    button.onclick = () => { picked = true; select(r.key); };
    return button;
  }), ...(excluded ? [el('p', { className: 'note', textContent: `条件を満たさない ${excluded} 案は表示していません。` })] : []));
}

function renderProblems() {
  const result = state.results.find((r) => r.key === selected);
  if (!result) {
    const reasons = [...new Set(state.results.filter((r) => r.message).map((r) => r.message))];
    $('problems').replaceChildren(...reasons.slice(0, 5).map((t) => el('p', { textContent: t })));
    return;
  }
  const item = (c) => el('details', { className: `check ${c.status}` },
    el('summary', { textContent: `${c.status === 'FAIL' ? '✖' : '?'} ${c.title}` }),
    el('p', { textContent: describe(library, c.message) }),
    el('p', { textContent: c.unverified_inputs.length ? `確認が必要な値: ${c.unverified_inputs.map((t) => describe(library, t)).join('、')}` : '' }),
    el('p', { textContent: c.measured != null ? `測定: ${JSON.stringify(c.measured)} / 要求: ${JSON.stringify(c.required)}` : '' }));
  const checks = result.report.checks;
  const fails = checks.filter((c) => c.status === 'FAIL');
  const unknown = checks.filter((c) => c.status === 'UNKNOWN');
  const passed = checks.filter((c) => c.status === 'PASS');
  const group = (title, children) => el('details', { className: 'group' }, el('summary', { textContent: title }), ...children);
  $('problems').replaceChildren(
    ...(fails.length ? fails.map(item) : [el('p', { textContent: '不合格はありません。' })]),
    group(`未確定 ${unknown.length}件(実測や資料が必要)`, unknown.map(item)),
    group(`合格 ${passed.length}件`, passed.map((c) => el('p', { textContent: c.title }))));
  if (result.report.approved_for_manufacturing) badge('製造承認可', 'good');
  else if (result.report.geometric_fail_count) badge(`不合格 ${result.report.geometric_fail_count}件 — 製造不可`, 'bad');
  else badge(`未確定 ${result.report.summary.UNKNOWN}件 — 製造承認は不可`, 'warn');
}

async function select(key) {
  selected = key;
  listSignature = '';
  renderCandidates();
  renderProblems();
  $('export').disabled = false;
  renderRating();
  const cacheKey = `${jobId}/${key}`;
  try {
    if (!meshCache.has(cacheKey)) {
      $('status').textContent = '表示形状を作成中…';
      meshCache.set(cacheKey, await api(`/api/jobs/${jobId}/mesh/${key}`));
    }
    if (selected === key) showMesh(meshCache.get(cacheKey));
    updateStatus();
  } catch (error) { $('status').textContent = error.message; }
}

function updateStatus() {
  $('progress').max = state.total || 1;
  $('progress').value = state.done;
  $('status').textContent = `${STATUS_TEXT[state.status] ?? state.status} ${state.done}/${state.total}${state.status === 'running' ? '' : ` ${state.message}`}`;
  const active = state.status === 'running' || state.status === 'paused' || state.status === 'starting' || state.status === 'stopping';
  $('start').disabled = active;
  $('pause').disabled = state.status !== 'running';
  $('stop').disabled = !active;
  $('resume').disabled = !(state.status === 'paused' || state.status === 'stopped' || state.status === 'time_limit');
}

async function poll() {
  clearTimeout(timer);
  if (!jobId) return;
  const id = jobId;
  const next = await api(`/api/jobs/${id}`);
  if (id !== jobId) return;
  state = next;
  if (restoring && state.request) restoreConditions();
  updateStatus();
  renderCandidates();
  if (state.best && state.best !== selected && !picked) await select(state.best);
  else if (!selected) {
    renderProblems();
    if (!['running', 'starting', 'paused', 'stopping'].includes(state.status)) {
      // a finished job without a best design still shows one of its candidates, if it has any
      const first = $('candidates').querySelector('button');
      if (first) first.click();
      else badge('条件を満たす案はありません', 'bad');
    }
  }
  if (state.status === 'needs_input') {
    badge('入力が必要です', 'bad');
    renderOverrides(state.results.flatMap((r) => r.missing || []));
  }
  if (['running', 'starting', 'paused', 'stopping'].includes(state.status)) timer = setTimeout(poll, 1000);
}

function openJob(id) {
  jobId = id;
  selected = null;
  picked = false;
  listSignature = '';
  $('export').disabled = true;
  $('candidates').replaceChildren();
  $('compare').hidden = true;
  $('rating').hidden = true;
  $('problems').replaceChildren();
  badge('探索中', '');
  poll();
}

async function refreshHistory() {
  const jobs = await api('/api/jobs');
  $('history').replaceChildren(el('option', { value: '', textContent: '—' }), ...jobs.map((j) => el('option', { value: j.id, textContent: `${j.id} ${j.name}` })));
}

$('start').onclick = async () => {
  try {
    $('start').disabled = true;
    const { id } = await api('/api/jobs', { request, time_limit: Number($('limit').value) * 60, use_ratings: useRatings });
    await refreshHistory();
    openJob(id);
  } catch (error) { $('status').textContent = error.message; $('start').disabled = false; }
};
for (const action of ['pause', 'stop', 'resume']) {
  $(action).onclick = async () => { await api(`/api/jobs/${jobId}/control`, { action }); setTimeout(poll, 300); };
}
$('export').onclick = async () => {
  $('export').disabled = true;
  $('status').textContent = '出力中…';
  try {
    const out = await api(`/api/jobs/${jobId}/export`, { key: selected });
    $('status').textContent = `${out.files.length}ファイルを出力: ${out.folder}`;
  } catch (error) { $('status').textContent = error.message; }
  $('export').disabled = false;
};
// opening a saved job also brings back the conditions it was designed with
let restoring = false;
function restoreConditions() {
  restoring = false;
  request = structuredClone(state.request);
  delete request.rules;            // adopted rules are attached by the server at start
  renderForm();
  remember();
}
$('history').onchange = () => {
  if (!$('history').value) return;
  restoring = true;
  openJob($('history').value);
};

const examples = await (async () => {
  competitions = await api('/api/competitions');
  library = Object.fromEntries((await api('/api/library')).map((c) => [c.id, c]));
  return api('/api/examples');
})();
$('example').replaceChildren(...Object.entries(examples).map(([key, value]) => el('option', { value: key, textContent: value.name })));
$('example').value = 'wro_two_wheel';
// ---- undo / redo of the conditions ----------------------------------------
const past = [], future = [];
let present = '';
function remember() {
  const now = JSON.stringify(request);
  if (now === present) return;
  if (present) past.push(present);
  if (past.length > 100) past.shift();
  present = now;
  future.length = 0;
  updateHistoryButtons();
}
function travel(from, to) {
  if (!from.length) return;
  to.push(present);
  present = from.pop();
  request = JSON.parse(present);
  renderForm();
  updateHistoryButtons();
}
function updateHistoryButtons() {
  $('undo').disabled = !past.length;
  $('redo').disabled = !future.length;
}
$('undo').onclick = () => travel(past, future);
$('redo').onclick = () => travel(future, past);
document.addEventListener('keydown', (e) => {
  if (!(e.ctrlKey || e.metaKey) || e.target.matches('input[type=text], textarea') || document.querySelector('dialog[open]')) return;
  const key = e.key.toLowerCase();
  if (key === 'z' && !e.shiftKey) { e.preventDefault(); travel(past, future); }
  else if (key === 'y' || (key === 'z' && e.shiftKey)) { e.preventDefault(); travel(future, past); }
});
// the form handlers update the request first; these run as the event bubbles up
$('tree').addEventListener('change', remember);
$('tree').addEventListener('click', (e) => e.target.closest('button') && queueMicrotask(remember));
const load = () => {
  request = structuredClone(examples[$('example').value]);
  renderForm();
  past.length = future.length = 0;
  present = JSON.stringify(request);
  updateHistoryButtons();
};
$('example').onchange = load;
initLibrary({
  api, el,
  onChange: (parts) => {
    library = Object.fromEntries(parts.map((c) => [c.id, c]));
    if (!request) return;
    if (request.components) request.components = request.components.filter((c) => library[c.id]);   // deleted parts leave the design
    renderForm();
  },
  addToDesign: (id) => {
    if (!request?.components) return false;
    const entry = request.components.find((c) => c.id === id);
    if (entry) entry.count += 1; else request.components.push({ id, count: 1, added: true });
    renderForm();
    remember();
    return true;
  },
});
initImprove({ api, el });
load();
refreshHistory();
setView('iso');
