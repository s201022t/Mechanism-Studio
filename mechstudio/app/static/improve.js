// Unattended improvement: start, stop and read its history.
const STATUS = { idle: '未実行', running: '実行中', completed: '完了', stopped: '停止', time_limit: '時間上限', error: 'エラー' };

export function initImprove({ api, el }) {
  const $ = (id) => document.getElementById(id);
  const dialog = $('improve-dialog');
  let timer = null;

  async function refresh() {
    clearTimeout(timer);
    if (!dialog.open) return;
    const state = await api('/api/improve');
    const adopted = Object.entries(state.adopted).map(([k, v]) => `${k} = ${v}`).join(', ') || 'なし(初期値)';
    const measured = Object.entries(state.baseline ?? {}).map(([name, s]) =>
      el('p', { textContent: `${name}: 解あり ${s.solved}件、形状の不合格なし ${s.clean}件${s.best ? `、最良の長さ ${s.best[2]} mm / ${s.best[3]} cm³` : ''}` }));
    const rows = [...state.history].reverse().map((h) => el('tr', {},
      ...[h.time.slice(5, 16), `${h.rule}: ${h.from} → ${h.to}`, h.adopted ? '採用' : '不採用', h.reason].map((t) => el('td', { textContent: t }))));
    $('improve-body').replaceChildren(
      el('p', { textContent: `${STATUS[state.status] ?? state.status} — ${state.message}(試行 ${state.tried}件)` }),
      el('p', { textContent: `採用中の規則: ${adopted}` }), ...measured,
      el('table', {}, el('tr', {}, ...['日時', '変更', '結果', '理由'].map((t) => el('th', { textContent: t }))), ...rows));
    $('improve-start').disabled = state.status === 'running';
    $('improve-reset').disabled = state.status === 'running';
    $('improve-stop').disabled = state.status !== 'running';
    if (state.status === 'running') timer = setTimeout(refresh, 2000);
  }

  const act = async (body) => {
    try { await api('/api/improve', body); } catch (error) { $('status').textContent = error.message; }
    setTimeout(refresh, 300);
  };
  $('open-improve').onclick = () => { dialog.showModal(); refresh(); };
  $('improve-close').onclick = () => dialog.close();
  $('improve-start').onclick = () => act({ action: 'start', minutes: Number($('improve-minutes').value) });
  $('improve-stop').onclick = () => act({ action: 'stop' });
  $('improve-reset').onclick = () => act({ action: 'reset' });
}
