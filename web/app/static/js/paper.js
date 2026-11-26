// 논문 표: 실험 고르기 → 모델 · 지표 → 표 (CSV · LaTeX · Markdown)
import {$, $$, api, esc, fmt, stamp, pct, rkeyLabel, store, copyText, download} from './core.js';

const T = {rows: [], methods: [], cols: null, pick: [], q: '', metrics: null, sort: 'n', rowlabel: 'instance', summary: true, exports: {}};
const METRIC_DEFS = {
  makespan: {head: 'Makespan', tex: '$C_{\\max}$', w: 'right', best: true, ko: 'makespan'},
  truck_wait: {head: 'Truck wait', tex: 'Truck wait', w: 'right', best: true, ko: '트럭 대기 합'},
  tw_int: {head: 'Int. wait', tex: 'Int.\\ wait', w: 'right', best: true, ko: 'AGV 대기 (DS·LD)'},
  tw_ext: {head: 'Ext. wait', tex: 'Ext.\\ wait', w: 'right', best: true, ko: '외부트럭 대기 (GI·GO)'},
  go_wait: {head: 'GO wait', tex: 'GO wait', w: 'right', best: true, ko: 'GO 대기 합'},
  impr_tw: {head: 'Δwait (%)', tex: '$\\Delta$wait (\\%)', w: 'right', ko: '트럭 대기 개선 (%)'},
  impr_ms: {head: 'Δms (%)', tex: '$\\Delta C_{\\max}$ (\\%)', w: 'right', ko: 'makespan 개선 (%)'},
  impr_gw: {head: 'ΔGO (%)', tex: '$\\Delta$GO (\\%)', w: 'right', ko: 'GO 대기 개선 (%)'},
  assist: {head: 'Assist', tex: 'Assist', w: 'right', ko: '지원 rehandle'},
  dev: {head: 'vs MIP (%)', tex: 'vs MIP (\\%)', w: 'right', ko: 'MIP 대비 (%)'},
  gap: {head: 'Gap (%)', tex: 'Gap (\\%)', w: 'right', ko: 'Gap (%)'},
  time: {head: 'Time (s)', tex: 'Time (s)', w: 'right', ko: '시간 (s)'},
  status: {head: 'Status', tex: 'Status', w: 'left', ko: '상태'},
};
const DEFAULT_METRICS = ['makespan', 'truck_wait', 'impr_tw', 'time'];
let page = null;

export async function renderPaper(p) {
  page = p;
  page.innerHTML = `<div class="page-h"><div><h1>논문 표</h1><div class="sub">저장된 실행을 골라 한 표로 모읍니다. 행마다 가장 작은 값은 굵게, 최적으로 증명된 값에는 * 를 붙입니다. 개선율은 같은 실행 · 같은 모드의 비교군 대비 감소율입니다.</div></div>
      <div class="acts"><button class="btn" id="btn-reload">새로고침</button></div></div>
    <section class="panel"><div class="panel-h"><h2><span class="numh">1</span> 표에 넣을 실험</h2><span class="note" id="pick-cnt"></span>
      <div class="acts"><input type="search" id="pq" placeholder="실험 · 인스턴스 · 실행자 검색" value="${esc(T.q)}" style="width:220px" aria-label="검색">
        <button class="btn sm" data-pq="vis">보이는 것 모두</button><button class="btn sm" data-pq="none">모두 빼기</button>
        <button class="btn sm" data-pq="recent">최근 10개</button><button class="btn sm" data-pq="latest">인스턴스별 최신</button></div></div>
      <div class="panel-b tight"><div class="scroll" style="border:none;border-radius:0;max-height:330px" id="picker"></div></div></section>
    <section class="panel"><div class="panel-h"><h2><span class="numh">2</span> 모델 · 지표</h2></div><div class="panel-b">
      <div class="sect"><div class="sect-h">모델</div><div class="chips" id="pm"></div></div>
      <div class="sect"><div class="sect-h">지표</div><div class="chips" id="pmet"></div></div>
      <div class="row"><label class="lbl" style="margin:0" for="psort">행 순서</label><select id="psort" style="width:auto">
          <option value="n">작업 수 오름차순</option><option value="name">이름순</option><option value="time">저장한 순서</option><option value="pick">고른 순서</option></select>
        <label class="lbl" style="margin:0 0 0 10px" for="prl">행 이름</label><select id="prl" style="width:auto">
          <option value="instance">인스턴스 이름</option><option value="run">실험 이름</option><option value="both">인스턴스 (실험)</option></select>
        <label class="chk" style="margin-left:10px"><input type="checkbox" id="psum"${T.summary ? ' checked' : ''}> 평균 행</label></div></div></section>
    <section class="panel"><div class="panel-h"><h2><span class="numh">3</span> 표</h2>
      <div class="acts"><button class="btn sm" id="x-csv">CSV 받기</button><button class="btn sm" id="x-tex">LaTeX 복사</button><button class="btn sm" id="x-md">Markdown 복사</button><span class="muted small" id="x-msg"></span></div></div>
      <div class="panel-b"><div class="tblwrap"><table class="paper" id="ptbl"></table></div>
        <details class="fold" style="margin-top:14px"><summary>LaTeX 원본 (booktabs)</summary><pre class="log" id="ptex" style="margin-top:8px;max-height:320px"></pre></details></div></section>`;
  $('#psort', page).value = T.sort; $('#prl', page).value = T.rowlabel;
  $('#btn-reload', page).onclick = load;
  $('#pq', page).oninput = e => { T.q = e.target.value; drawPicker(); };
  $$('[data-pq]', page).forEach(b => b.onclick = () => {
    const k = b.dataset.pq;
    if (k === 'vis') setPick(T.pick.concat(visible().map(r => r.run_id).filter(id => !T.pick.includes(id))));
    if (k === 'none') setPick([]);
    if (k === 'recent') setPick(T.rows.slice().sort((a, b) => b.created_at - a.created_at).slice(0, 10).map(r => r.run_id));
    if (k === 'latest') { const m = new Map(); T.rows.forEach(r => { const key = r.instance_id || r.instance_name, p = m.get(key); if (!p || r.created_at > p.created_at) m.set(key, r); }); setPick([...m.values()].map(r => r.run_id)); }
  });
  $('#psort', page).onchange = e => { T.sort = e.target.value; drawTable(); };
  $('#prl', page).onchange = e => { T.rowlabel = e.target.value; drawTable(); };
  $('#psum', page).onchange = e => { T.summary = e.target.checked; drawTable(); };
  const msg = t => { $('#x-msg', page).textContent = t; setTimeout(() => { const m = $('#x-msg', page); if (m) m.textContent = ''; }, 2000); };
  $('#x-tex', page).onclick = () => T.exports.tex && copyText(T.exports.tex).then(() => msg('LaTeX 를 복사했습니다'));
  $('#x-md', page).onclick = () => T.exports.md && copyText(T.exports.md).then(() => msg('Markdown 을 복사했습니다'));
  $('#x-csv', page).onclick = () => T.exports.csv && download('rehandle_comparison.csv', '\ufeff' + T.exports.csv, 'text/csv;charset=utf-8');
  await load();
}
async function load() {
  const d = await api('/api/table');
  T.rows = d.rows || []; T.methods = d.methods || [];
  if (!T.cols) T.cols = new Set(T.methods.map(m => m.key));
  T.methods.forEach(m => { if (!T.seen || !T.seen.has(m.key)) T.cols.add(m.key); });
  T.seen = new Set(T.methods.map(m => m.key));
  if (!T.metrics) T.metrics = new Set(store.get('rw_tbl_metrics', DEFAULT_METRICS));
  const live = new Set(T.rows.map(r => r.run_id)), saved = store.get('rw_table_pick', null);
  T.pick = Array.isArray(saved) ? saved.filter(x => live.has(x)) : [];
  if (!T.pick.length) T.pick = T.rows.map(r => r.run_id);
  drawChips(); drawPicker(); drawTable();
}
const label = k => (T.methods.find(m => m.key === k) || {}).label || rkeyLabel(k);
function drawChips() {
  $('#pm', page).innerHTML = T.methods.map(m => `<button class="chip${T.cols.has(m.key) ? ' on' : ''}" data-mk="${esc(m.key)}" aria-pressed="${T.cols.has(m.key)}">${esc(m.label)}</button>`).join('') || '<span class="muted">저장된 결과가 없습니다.</span>';
  $('#pmet', page).innerHTML = Object.entries(METRIC_DEFS).map(([k, d]) => `<button class="chip${T.metrics.has(k) ? ' on' : ''}" data-mt="${k}" aria-pressed="${T.metrics.has(k)}">${esc(d.ko)}</button>`).join('');
  $$('[data-mk]', page).forEach(b => b.onclick = () => { T.cols.has(b.dataset.mk) ? T.cols.delete(b.dataset.mk) : T.cols.add(b.dataset.mk); drawChips(); drawTable(); });
  $$('[data-mt]', page).forEach(b => b.onclick = () => { T.metrics.has(b.dataset.mt) ? T.metrics.delete(b.dataset.mt) : T.metrics.add(b.dataset.mt);
    store.set('rw_tbl_metrics', [...T.metrics]); drawChips(); drawTable(); });
}
const visible = () => { const q = T.q.trim().toLowerCase(); return q ? T.rows.filter(r => [r.label, r.instance_name, r.owner, r.instance_id].some(v => String(v || '').toLowerCase().includes(q))) : T.rows; };
function setPick(list) { T.pick = list.slice(); store.set('rw_table_pick', T.pick); drawPicker(); drawTable(); }
function drawPicker() {
  const rows = visible(), chosen = new Set(T.pick), box = $('#picker', page);
  $('#pick-cnt', page).textContent = `${T.pick.length} / ${T.rows.length}개 고름`;
  if (!T.rows.length) { box.innerHTML = '<div class="empty">저장된 실행 결과가 없습니다.</div>'; return; }
  box.innerHTML = `<table class="tbl pick"><thead><tr><th style="width:30px"></th><th>실험</th><th>인스턴스</th><th class="num">n · RH</th><th>모델 (makespan / 트럭 대기)</th><th>저장</th></tr></thead><tbody>
    ${rows.map(r => `<tr data-pk="${esc(r.run_id)}" class="${chosen.has(r.run_id) ? 'on' : ''}"><td><input type="checkbox"${chosen.has(r.run_id) ? ' checked' : ''} aria-label="${esc(r.label)} 고르기"></td>
      <td><b>${esc(r.label)}</b></td><td class="muted">${esc(r.instance_name)}</td><td class="num muted">${r.n_jobs} · ${r.n_rh}</td>
      <td>${Object.entries(r.methods).map(([k, v]) => `<span class="mchip${v.optimal ? ' opt' : ''}">${esc(label(k).split(' ')[0])} ${fmt(v.makespan)}/${fmt(v.truck_wait)}</span>`).join('')}</td>
      <td class="small muted" style="white-space:nowrap">${stamp(r.created_at)}</td></tr>`).join('') || '<tr><td colspan="6" class="muted">검색과 맞는 실행이 없습니다.</td></tr>'}</tbody></table>`;
  $$('[data-pk]', box).forEach(tr => tr.onclick = () => {
    const id = tr.dataset.pk, i = T.pick.indexOf(id);
    i < 0 ? T.pick.push(id) : T.pick.splice(i, 1); store.set('rw_table_pick', T.pick);
    tr.classList.toggle('on', i < 0); tr.querySelector('input').checked = i < 0;
    $('#pick-cnt', page).textContent = `${T.pick.length} / ${T.rows.length}개 고름`; drawTable();
  });
}
function rowLabel(r) {
  const inst = r.instance_name || r.label;
  if (T.rowlabel === 'run') return r.label || inst;
  if (T.rowlabel === 'both') return (r.label && r.label !== inst) ? `${inst} (${r.label})` : inst;
  return inst;
}
function tableRows() {
  const chosen = new Set(T.pick), rows = T.rows.filter(r => chosen.has(r.run_id));
  if (T.sort === 'pick') { const o = new Map(T.pick.map((id, i) => [id, i])); rows.sort((a, b) => o.get(a.run_id) - o.get(b.run_id)); }
  else if (T.sort === 'name') rows.sort((a, b) => rowLabel(a).localeCompare(rowLabel(b), 'ko'));
  else if (T.sort === 'time') rows.sort((a, b) => a.created_at - b.created_at);
  else rows.sort((a, b) => a.n_jobs - b.n_jobs || a.created_at - b.created_at);
  return rows;
}
function cellValue(row, key, metric) {
  const c = row.methods[key]; if (!c) return null;
  if (metric === 'gap') return typeof c.gap === 'number' ? c.gap * 100 : null;
  if (metric === 'status') return c.status || null;
  if (metric.startsWith('impr_')) {
    const [bk, vv] = key.split('@'); if (bk === 'baseline') return null;
    const b = row.methods[vv ? 'baseline@' + vv : 'baseline']; if (!b) return null;
    return pct(b[{impr_ms: 'makespan', impr_tw: 'truck_wait', impr_gw: 'go_wait'}[metric]], c[{impr_ms: 'makespan', impr_tw: 'truck_wait', impr_gw: 'go_wait'}[metric]]);
  }
  if (metric === 'assist') return (c.n_rh != null && key.split('@')[0] !== 'baseline') ? c.assist : null;
  if (metric === 'dev') return c.rpd != null ? c.rpd : (c.dev != null ? c.dev : null);
  return c[metric] ?? null;
}
function cellText(row, key, metric, methods) {
  const v = cellValue(row, key, metric);
  if (v === null || v === undefined) return {text: '–', bold: false};
  if (metric === 'status') return {text: String(v), bold: false};
  if (metric === 'assist') return {text: `${v}/${row.methods[key].n_rh}`, bold: false};
  const fixed = ['time', 'gap', 'dev'].includes(metric) || metric.startsWith('impr_');
  let text = (!fixed && Number.isInteger(v)) ? String(v) : v.toFixed(metric === 'time' ? 2 : 1), bold = false;
  if (METRIC_DEFS[metric].best && methods.length > 1) {
    let best = null; methods.forEach(m => { const x = cellValue(row, m.key, metric); if (typeof x === 'number' && (best === null || x < best - 1e-9)) best = x; });
    bold = best !== null && Math.abs(v - best) < 1e-9;
  }
  if (row.methods[key].optimal && row.methods[key].objective_name === metric) text += '*';
  return {text, bold};
}
function summaryRow(rows, methods, metrics) {
  const out = {};
  methods.forEach(m => { out[m.key] = {}; metrics.forEach(k => {
    if (k === 'status' || k === 'assist') { out[m.key][k] = null; return; }
    const vals = rows.map(r => cellValue(r, m.key, k)).filter(v => typeof v === 'number');
    out[m.key][k] = vals.length ? vals.reduce((a, b) => a + b, 0) / vals.length : null; }); });
  return out;
}
function drawTable() {
  const methods = T.methods.filter(m => T.cols.has(m.key)), metrics = Object.keys(METRIC_DEFS).filter(k => T.metrics.has(k)), rows = tableRows(), t = $('#ptbl', page);
  if (!rows.length || !methods.length || !metrics.length) {
    t.innerHTML = `<tbody><tr><td class="muted" style="padding:18px">${!T.rows.length ? '저장된 실행 결과가 없습니다.' : !rows.length ? '1 에서 표에 넣을 실험을 고르세요.' : !methods.length ? '2 에서 모델을 하나 이상 고르세요.' : '2 에서 지표를 하나 이상 고르세요.'}</td></tr></tbody>`;
    T.exports = {}; $('#ptex', page).textContent = ''; return;
  }
  const span = metrics.length;
  const h1 = '<tr><th colspan="4" class="lead"></th>' + methods.map(m => `<th colspan="${span}" class="grp">${esc(m.label)}</th>`).join('') + '</tr>';
  const h2 = '<tr><th class="lead">Instance</th><th class="num">n</th><th class="num">RH</th><th class="num">Bays</th>' +
    methods.map(() => metrics.map(k => `<th class="${METRIC_DEFS[k].w === 'right' ? 'num' : ''}">${esc(METRIC_DEFS[k].head)}</th>`).join('')).join('') + '</tr>';
  const body = rows.map(r => `<tr><td class="lead" title="${esc(r.label)}">${esc(rowLabel(r))}</td><td class="num">${r.n_jobs}</td><td class="num">${r.n_rh}</td><td class="num">${r.n_bay}</td>` +
    methods.map(m => metrics.map(k => { const {text, bold} = cellText(r, m.key, k, methods);
      return `<td class="${METRIC_DEFS[k].w === 'right' ? 'num' : ''}">${bold ? '<b>' : ''}${esc(text)}${bold ? '</b>' : ''}</td>`; }).join('')).join('') + '</tr>').join('');
  let foot = '';
  if (T.summary) { const s = summaryRow(rows, methods, metrics);
    foot = `<tr><td class="lead">평균 (n=${rows.length})</td><td></td><td></td><td></td>` + methods.map(m => metrics.map(k => { const v = s[m.key][k];
      return `<td class="${METRIC_DEFS[k].w === 'right' ? 'num' : ''}">${typeof v === 'number' ? v.toFixed(k === 'time' ? 2 : 1) : '–'}</td>`; }).join('')).join('') + '</tr>'; }
  t.innerHTML = `<thead>${h1}${h2}</thead><tbody>${body}</tbody>` + (foot ? `<tfoot>${foot}</tfoot>` : '');
  T.exports = buildExports(rows, methods, metrics); $('#ptex', page).textContent = T.exports.tex;
}
function buildExports(rows, methods, metrics) {
  const head = ['Instance', 'n', 'RH', 'Bays']; methods.forEach(m => metrics.forEach(k => head.push(`${m.label} ${METRIC_DEFS[k].head}`)));
  const data = rows.map(r => { const l = [rowLabel(r), r.n_jobs, r.n_rh, r.n_bay]; methods.forEach(m => metrics.forEach(k => l.push(cellText(r, m.key, k, methods).text))); return l; });
  const q = v => { const s = String(v ?? ''); return /[",\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s; };
  const csv = [head, ...data].map(r => r.map(q).join(',')).join('\n');
  const md = ['| ' + head.join(' | ') + ' |', '|' + head.map(() => '---').join('|') + '|', ...data.map(r => '| ' + r.join(' | ') + ' |')].join('\n');
  const texEsc = s => String(s ?? '').replace(/([&%$#_{}])/g, '\\$1').replace(/–/g, '--').replace(/\*/g, '$^{*}$');
  const align = 'lrrr' + methods.map(() => metrics.map(k => METRIC_DEFS[k].w === 'right' ? 'r' : 'l').join('')).join('');
  const span = metrics.length;
  const texLabel = m => { const [k, v] = m.key.split('@'); const n = k === 'baseline' ? 'Baseline' : (k === 'coop' ? 'Cooperative' : (k === 'coop_swap' ? 'Cooperative + swap' : k));
    return v ? `${n} (${v === 'bk' ? 'with BK' : 'main only'})` : n; };
  let grp = ' & & & '; const cmid = []; let col = 5;
  methods.forEach((m, i) => { grp += (i ? ' & ' : '') + `\\multicolumn{${span}}{c}{${texLabel(m)}}`; cmid.push(`\\cmidrule(lr){${col}-${col + span - 1}}`); col += span; });
  grp += ' \\\\';
  const sub = ['Instance', '$n$', 'RH', 'Bays'].concat(methods.flatMap(() => metrics.map(k => METRIC_DEFS[k].tex))).join(' & ') + ' \\\\';
  const bodyTex = rows.map(r => { const c = [texEsc(rowLabel(r)), r.n_jobs, r.n_rh, r.n_bay];
    methods.forEach(m => metrics.forEach(k => { const {text, bold} = cellText(r, m.key, k, methods); c.push(bold ? `\\textbf{${texEsc(text)}}` : texEsc(text)); }));
    return '  ' + c.join(' & ') + ' \\\\'; }).join('\n');
  let sumTex = '';
  if (T.summary) { const s = summaryRow(rows, methods, metrics), c = [`Average ($N=${rows.length}$)`, '', '', ''];
    methods.forEach(m => metrics.forEach(k => { const v = s[m.key][k]; c.push(typeof v === 'number' ? v.toFixed(k === 'time' ? 2 : 1) : '--'); }));
    sumTex = '\n  \\midrule\n  ' + c.join(' & ') + ' \\\\'; }
  const tex = ['\\begin{table}[t]', '\\centering', '\\caption{Baseline vs.\\ cooperative rehandling under predetermined sequences}',
    '\\label{tab:rehandle-coop}', '\\small', `\\begin{tabular}{${align}}`, '\\toprule', grp, cmid.join(' '), sub, '\\midrule',
    bodyTex + sumTex, '\\bottomrule', '\\end{tabular}', '\\par\\smallskip',
    '\\footnotesize Bold: best value per instance; $^{*}$: proven optimal for the objective used. $\\Delta$: reduction relative to the baseline of the same run.', '\\end{table}'].join('\n');
  return {csv, md, tex};
}
