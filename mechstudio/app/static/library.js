import { drawing } from './dimensions.js';
import { PARAM_LABELS } from './labels.js';
// Part library editor: add, edit, duplicate, delete and STEP import.
const CATEGORY = { controller: '制御基板', motor: 'モータ', wheel: 'タイヤ', servo: 'サーボ', sensor: 'センサ基板', adc: 'ADC基板', battery: '電池', caster: 'キャスター', breadboard: 'ブレッドボード', mechanical: '機構部品', printer: '造形機' };
const CONFIDENCE = { measured: '実測した', datasheet: '公式資料', prototype_verified: '試作で確認', drawing_reading: '図面・CAD読取り', listing: '販売ページ', user_reported: '利用者申告', derived: '導出値', identity_candidate: '同一品候補', planning: '仮値', assumed: '仮定', design_rule: '設計規則', unknown: '不明' };
const ORIGIN = { builtin: '同梱', user: '追加', override: '変更あり' };
const BOX = ['length_x', 'length_y', 'height'];
const BOARD = ['board_x', 'board_y', 'board_thickness', 'component_height', 'underside_height', 'hole_pitch_x', 'hole_pitch_y', 'hole_pattern_offset_x', 'hole_pattern_offset_y'];
const TEMPLATE = {
  controller: BOARD, motor: ['body_diameter', 'gear_length', 'motor_length', 'shaft_diameter', 'shaft_length', 'dflat_thickness', 'dflat_length', 'mount_hole_spacing', 'boss_diameter', 'boss_length', 'shaft_offset', 'connector_width', 'connector_height', 'connector_depth'],
  wheel: ['outer_diameter', 'inner_diameter', 'width'], caster: ['height', 'body_diameter'],
  servo: ['length_x', 'length_y', 'height', 'angle_range', 'torque', 'shaft_offset'],
  sensor: BOX, adc: BOX, battery: BOX, breadboard: BOX, mechanical: BOX, printer: ['build_x', 'build_y', 'build_z'],
};

export function initLibrary({ api, el, onChange, addToDesign }) {
  const $ = (id) => document.getElementById(id);
  const dialog = $('library-dialog');
  let parts = [];
  let draft = null;                 // the record being edited

  const say = (text, bad = false) => { $('lib-message').textContent = text; $('lib-message').style.color = bad ? '#c0362c' : ''; };
  const options = (map, value) => {
    const select = el('select', {}, ...Object.entries(map).map(([v, t]) => el('option', { value: v, textContent: t })));
    select.value = value;
    return select;
  };
  const record = (c) => ({ id: c.id, name: c.name, category: c.category, manufacturer: c.manufacturer, part_number: c.part_number,
    revision: c.revision, color: c.color, params: structuredClone(c.params), ports: structuredClone(c.ports), notes: c.notes });
  const blank = (category) => Object.fromEntries(TEMPLATE[category].map((n) => [n, { value: null, unit: n === 'angle_range' ? 'deg' : n === 'torque' ? 'Nmm' : 'mm', confidence: 'unknown', source: '' }]));

  async function reload(selected) {
    parts = await api('/api/library');
    onChange(parts);
    renderList();
    const found = parts.find((p) => p.id === selected);
    if (found) edit(record(found), found.origin);
  }

  function renderList() {
    $('lib-list').replaceChildren(...parts.map((p) => {
      const button = el('button', { className: `candidate${draft?.id === p.id ? ' selected' : ''}` }, p.name,
        el('small', { textContent: `${CATEGORY[p.category]} / ${ORIGIN[p.origin]}` }));
      button.onclick = () => { edit(record(p), p.origin); renderList(); };
      return button;
    }));
  }

  function edit(data, origin) {
    // every bought part can be given a mass; an empty one stays unknown
    if (data.category !== 'printer') data.params.mass ??= { value: null, unit: 'g', confidence: 'unknown', source: '' };
    draft = data;
    say('');
    const field = (label, input) => el('label', { className: 'row' }, el('span', { textContent: label }), input);
    const text = (key, label) => {
      const input = el('input', { type: 'text', value: draft[key] ?? '' });
      input.oninput = () => { draft[key] = input.value.trim() || null; };
      return field(label, input);
    };
    const category = options(CATEGORY, draft.category);
    category.onchange = () => {
      draft.category = category.value;
      draft.params = { ...blank(category.value), ...Object.fromEntries(Object.entries(draft.params).filter(([, v]) => v.value != null)) };
      edit(draft, origin);
    };
    const rows = Object.entries(draft.params).map(([name, p]) => {
      const value = el('input', { type: 'number', step: 'any', min: 0, value: p.value ?? '', title: name });
      const confidence = options(CONFIDENCE, p.confidence);
      const source = el('input', { type: 'text', value: p.source ?? '', placeholder: '根拠(資料名・測定方法)' });
      value.oninput = () => {
        p.value = value.value === '' ? null : Number(value.value);
        if (p.value != null && p.confidence === 'unknown') { p.confidence = 'planning'; confidence.value = 'planning'; }
      };
      confidence.onchange = () => { p.confidence = confidence.value; };
      source.oninput = () => { p.source = source.value; };
      const remove = el('button', { textContent: '×', title: `${name} を削除` });
      remove.onclick = () => { delete draft.params[name]; edit(draft, origin); };
      return el('div', { className: 'param' }, el('span', { textContent: PARAM_LABELS[name] ?? name, title: `${name} ${p.note ?? ''}`, title_name: name }), value, el('span', { textContent: p.unit }), confidence, source, remove);
    });
    const extra = el('input', { type: 'text', placeholder: '寸法名を追加 (例: connector_depth)' });
    const addParam = el('button', { textContent: '追加' });
    addParam.onclick = () => {
      const name = extra.value.trim();
      if (!/^[a-z][a-z0-9_]*$/.test(name) || name in draft.params) return say('寸法名は英小文字と_で、重複しない名前にしてください', true);
      draft.params[name] = { value: null, unit: 'mm', confidence: 'unknown', source: '' };
      edit(draft, origin);
    };
    let figure = drawing(el, draft.category, draft.params);
    const redraw = (name) => { const next = drawing(el, draft.category, draft.params); figure.replaceWith(next); figure = next; figure.highlight(name); };
    rows.forEach((row) => {
      const name = row.querySelector('span').title_name;
      row.addEventListener('focusin', () => figure.highlight(name));
      row.addEventListener('change', () => redraw(name));
    });
    const ports = el('textarea', { rows: 5, value: JSON.stringify(draft.ports ?? [], null, 1), spellcheck: false });

    const save = el('button', { textContent: '保存', className: 'primary' });
    save.onclick = async () => {
      try {
        draft.ports = JSON.parse(ports.value || '[]');
        await api('/api/library', { component: draft });
        await reload(draft.id);
        say('保存しました');
      } catch (error) { say(error.message, true); }
    };
    const copy = el('button', { textContent: '複製' });
    copy.onclick = () => { edit({ ...structuredClone(draft), id: `${draft.id}-copy`, name: `${draft.name} (複製)` }, null); renderList(); say('IDと名前を直して保存してください'); };
    const remove = el('button', { textContent: origin === 'override' ? '同梱の値に戻す' : '削除', disabled: origin !== 'user' && origin !== 'override' });
    remove.onclick = async () => {
      if (!window.confirm(`${draft.name} の${origin === 'override' ? '変更を取り消し' : '登録を削除し'}ますか?(元に戻せません)`)) return;
      try {
        const id = draft.id;
        await api('/api/library/delete', { id });
        draft = null;
        $('lib-form').replaceChildren();
        await reload(id);
        say('削除しました');
      } catch (error) { say(error.message, true); }
    };
    const use = el('button', { textContent: '今の設計に追加', disabled: !origin });
    use.onclick = () => say(addToDesign(draft.id) ? '設計の部品一覧に追加しました' : 'この対象には部品を追加できません', false);

    const id = el('input', { type: 'text', value: draft.id, disabled: !!origin });
    id.oninput = () => { draft.id = id.value.trim(); };
    $('lib-form').replaceChildren(
      field('ID(英小文字・数字・-)', id), text('name', '名称'), field('種類', category),
      text('manufacturer', 'メーカー'), text('part_number', '型番'), text('revision', '版'),
      el('h2', { textContent: '寸法図' }), figure,
      el('h2', { textContent: '寸法と根拠(PASSにできるのは 実測・公式資料・試作で確認 だけ)' }), ...rows,
      el('div', { className: 'row' }, extra, addParam),
      el('details', {}, el('summary', { textContent: '配線の出口(JSON)' }), ports),
      el('div', { className: 'actions' }, save, copy, remove, use));
  }

  $('open-library').onclick = async () => { await reload(draft?.id); dialog.showModal(); };
  $('lib-close').onclick = () => dialog.close();
  $('lib-new').onclick = () => { edit({ id: 'my-part', name: '新しい部品', category: 'sensor', manufacturer: null, part_number: null, revision: null, params: blank('sensor'), ports: [], notes: [] }, null); renderList(); };
  $('lib-step').onchange = async (event) => {
    const file = event.target.files[0];
    event.target.value = '';
    if (!file) return;
    say(`${file.name} を読み込み中…`);
    try {
      const data = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result.slice(reader.result.indexOf(',') + 1));
        reader.onerror = () => reject(reader.error);
        reader.readAsDataURL(file);
      });
      const found = await api('/api/library/import', { filename: file.name, data });
      const slug = file.name.replace(/\.[^.]+$/, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || 'imported-part';
      const board = !!found.pattern;
      edit({ id: slug, name: file.name.replace(/\.[^.]+$/, ''), category: board ? 'controller' : 'sensor', manufacturer: null, part_number: null, revision: null,
        params: board ? { ...blank('controller'), ...found.pattern } : found.params, ports: [], notes: [] }, null);
      renderList();
      say(`外形 ${found.size.join(' × ')} mm、ソリッド ${found.solids}個${board ? '、4穴の基板として読み取りました' : ''}。値と向きを確認して保存してください`);
    } catch (error) { say(error.message, true); }
  };
}
