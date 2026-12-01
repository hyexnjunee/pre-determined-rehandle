// 실행 ① 인스턴스: 지금 인스턴스 요약 · 가져오기(실험 세트 · 저장된 것 · 무작위 · 실데이터 · 예제 · JSON) · 편집
import {$, $$, api, post, esc, fmt, deep, stamp, state, emit, store, download} from './core.js';
import {previewSVG, setPlot, setSpark, hoursSVG, SET_TAG} from './charts.js';

const UI = {src: store.get('rw_src', 'sets'), edit: false, json: false};
const SETS = {data: null, set: '', filter: '', pick: null, axis: 'avg', msg: ''};
const REAL = {status: null, day: null, cand: null, candFilter: '', candPick: null, form: null, msg: ''};
const SAVED = {list: null, q: ''};
let host = null;

export function setInstance(inst, src) {
  state.instance = deep(inst);
  state.instanceSrc = src || '';
  if (host && document.body.contains(host)) { renderSummary(); renderEditor(); }
  validateSoon();
}

// ---------------------------------------------------------------- 검증 (서버) · 요약 숫자
let vTimer = null;
export function validateSoon() {
  clearTimeout(vTimer);
  vTimer = setTimeout(async () => {
    const res = await post('/api/validate', {instance: state.instance});
    state.validation = res.validation || {errors: [], warnings: []};
    state.compat = res.compatibility || {};
    if (host && document.body.contains(host)) renderValidation();
    emit('validated');
  }, 160);
}
export function instFacts(i) {
  const jobs = i.seq_sc.concat(i.seq_lc), main = jobs.filter(j => j.type !== 'BK');
  const cnt = t => jobs.filter(j => j.type === t).length;
  const rc = t => jobs.filter(j => j.type === t).reduce((a, j) => a + (+j.r_c || 0), 0);
  return {sc: i.seq_sc.filter(j => j.type !== 'BK').length, lc: i.seq_lc.filter(j => j.type !== 'BK').length, main: main.length,
    ds: cnt('DS'), ld: cnt('LD'), gi: cnt('GI'), go: cnt('GO'), rhLd: rc('LD'), rhGo: rc('GO'), rh: rc('LD') + rc('GO'),
    bk: cnt('BK'), bays: i.block.n_bay, hours: (i.meta || {}).time_window ? i.meta.time_window / 3600 : null};
}

// ---------------------------------------------------------------- 화면
export function renderInstanceStep(el) {
  host = el;
  host.innerHTML = `
    <section class="panel" id="inst-sum"></section>
    <section class="panel" id="inst-editor" hidden></section>
    <section class="panel">
      <div class="panel-h"><h2>다른 인스턴스 가져오기</h2><span class="note">고르면 위의 지금 인스턴스가 바뀝니다</span></div>
      <div class="panel-b src">
        <div class="seg" role="tablist">${[['sets', '실험 세트'], ['saved', '저장된 인스턴스'], ['gen', '무작위 생성'], ['real', '실데이터 구간'], ['ex', '예제 · JSON']]
          .map(([k, t]) => `<button data-src="${k}" class="${UI.src === k ? 'on' : ''}" role="tab" aria-selected="${UI.src === k}">${t}</button>`).join('')}</div>
        <div id="src-body"></div>
      </div>
    </section>`;
  $$('[data-src]', host).forEach(b => b.onclick = () => { UI.src = b.dataset.src; store.set('rw_src', UI.src);
    $$('[data-src]', host).forEach(x => { x.classList.toggle('on', x === b); x.setAttribute('aria-selected', x === b); }); renderSource(); });
  renderSummary(); renderEditor(); renderSource(); renderValidation();
}

function renderSummary() {
  const i = state.instance, f = instFacts(i), box = $('#inst-sum', host), act = (i.meta || {}).actual;
  const fact = (k, v, cls = '', small = '') => `<div class="fact ${cls}"><div class="k">${k}</div><div class="v">${v}${small ? ` <small>${small}</small>` : ''}</div></div>`;
  box.innerHTML = `<div class="panel-h"><h2>지금 인스턴스</h2>
      <div class="acts"><button class="btn" id="btn-edit">${UI.edit ? '편집 닫기' : '편집'}</button>
        <button class="btn" id="btn-json-dl">JSON 받기</button><a class="btn y" href="#/run/2">다음: 모델 고르기</a></div></div>
    <div class="panel-b"><div class="inst-head">
      <div>
        <div class="inst-name">${esc(i.name || i.id)}</div>
        <div class="inst-src">${esc(state.instanceSrc || '')}${state.instanceSrc ? ' · ' : ''}id <code>${esc(i.id)}</code></div>
        <div class="facts">
          ${fact('SC 본 작업', f.sc, 'sc', `DS ${f.ds} · LD ${f.ld}`)}
          ${fact('LC 본 작업', f.lc, 'lc', `GI ${f.gi} · GO ${f.go}`)}
          ${fact('rehandle', f.rh, '', `적하 ${f.rhLd} · 반출 ${f.rhGo}`)}
          ${f.bk ? fact('크레인을 쓸 수 없는 시간', f.bk, 'bk', 'BK') : ''}
          ${fact('야드', f.bays, '', 'bay')}
          ${f.hours ? fact('구간', f.hours, '', '시간') : ''}
          ${act && act.truck_wait_sum != null ? fact('실제 Σ 트럭 대기', fmt(act.truck_wait_sum), '', 's') : ''}
        </div>
        ${i.note ? `<div class="hint" style="max-width:760px">${esc(i.note)}</div>` : ''}
        <div id="inst-val" style="margin-top:12px"></div>
      </div>
      <div class="preview">${previewSVG(i)}</div>
    </div></div>`;
  $('#btn-edit', box).onclick = () => { UI.edit = !UI.edit; renderSummary(); renderEditor(); renderValidation();
    if (UI.edit) $('#inst-editor', host).scrollIntoView({behavior: 'smooth', block: 'start'}); };
  $('#btn-json-dl', box).onclick = () => download((i.id || 'instance') + '.json', JSON.stringify(i, null, 2), 'application/json');
}
function renderValidation() {
  const el = $('#inst-val', host); if (!el) return;
  const v = state.validation || {errors: [], warnings: []};
  el.innerHTML = (v.errors.length ? `<div class="msg err"><b>고쳐야 실행할 수 있습니다</b><br>${v.errors.map(esc).join('<br>')}</div>` : '') +
    (v.warnings.length ? `<div class="msg warn">${v.warnings.map(esc).join('<br>')}</div>` : '');
}

// ---------------------------------------------------------------- 편집 (파라미터 · 작업 순서)
function renderEditor() {
  const box = $('#inst-editor', host); if (!box) return;
  box.hidden = !UI.edit;
  if (!UI.edit) { box.innerHTML = ''; return; }
  const i = state.instance, p = i.params, b = i.block;
  const num = (id, label, v, extra = '', hint = '') => `<div><label for="${id}">${label}</label><input id="${id}" type="number" step="any" value="${v ?? ''}" ${extra}>${hint ? `<div class="hint">${hint}</div>` : ''}</div>`;
  box.innerHTML = `<div class="panel-h"><h2>편집</h2><span class="note">바꾸면 바로 위 요약 · 미리보기 · 검증에 반영됩니다</span>
      <div class="acts"><button class="btn" id="btn-edit-close">닫기</button></div></div>
    <div class="panel-b">
      <div class="formsec"><h4>이름</h4><div class="grid g3">
        <div><label for="e-name">이름</label><input id="e-name" value="${esc(i.name || '')}"></div>
        <div><label for="e-id">ID</label><input id="e-id" value="${esc(i.id || '')}"></div>
        <div><label for="e-note">메모</label><input id="e-note" value="${esc(i.note || '')}"></div></div></div>
      <div class="formsec"><h4>야드 · 시간 파라미터 <span class="note">초 단위 실데이터 값: t̂ 2.1 · 집기/놓기 58/92 · rehandle 118 · ρ 111. 실험 세트는 구간마다 크레인별 집기/놓기가 따로 들어 있음</span></h4>
        <div class="grid gauto">
          ${num('p-nbay', '야드 bay 수 N', b.n_bay, 'min="3" step="1"', `해측 TP 0 · 육측 TP ${b.n_bay + 1}`)}
          ${num('p-t_hat', 't̂ (bay 1칸 이동)', p.t_hat)}
          ${num('p-safety', '안전 여유', p.safety_margin, 'step="1"', `안전거리 ${(+p.safety_margin) + 1} bay`)}
          ${num('p-pick', '집기 시간', p.pick)}${num('p-drop', '놓기 시간', p.drop)}
          ${num('p-rh', '제자리 rehandle 1개 ρ', p.rh_inplace)}
          ${num('p-rhh', 'rehandle 집기 + 놓기 (비우면 본 작업과 같음)', p.rh_handle ?? '')}
          ${num('p-ready', '기본 a (작업 가능 시각)', p.default_ready, 'min="0"')}
          ${num('p-picksc', 'SC 본 작업 집기 (비우면 공통)', p.pick_sc ?? '')}${num('p-dropsc', 'SC 본 작업 놓기 (비우면 공통)', p.drop_sc ?? '')}
          ${num('p-picklc', 'LC 본 작업 집기 (비우면 공통)', p.pick_lc ?? '')}${num('p-droplc', 'LC 본 작업 놓기 (비우면 공통)', p.drop_lc ?? '')}
          ${num('p-scinit', 'SC 시작 위치 (bay)', b.sc_init, 'min="0" placeholder="해측 TP 0"')}
          ${num('p-lcinit', 'LC 시작 위치 (bay)', b.lc_init, 'min="0" placeholder="육측 TP"')}
        </div></div>
      <div class="formsec"><h4>작업 순서 <span class="note">위에서 아래 순서가 곧 정해진 순서(predetermined sequence). rh_d = rehandle 마다 내려놓을 bay, 비우면 제자리</span></h4>
        <div class="editor-grid">${seqBox('sc')}${seqBox('lc')}</div></div>
    </div>`;
  $('#btn-edit-close', box).onclick = () => { UI.edit = false; renderSummary(); renderEditor(); renderValidation(); };
  const setP = () => {
    const v = id => $('#' + id, box).value;
    i.name = v('e-name'); i.id = v('e-id'); i.note = v('e-note');
    b.n_bay = +v('p-nbay'); b.sc_init = v('p-scinit') === '' ? null : +v('p-scinit'); b.lc_init = v('p-lcinit') === '' ? null : +v('p-lcinit');
    p.t_hat = +v('p-t_hat'); p.safety_margin = +v('p-safety'); p.pick = +v('p-pick'); p.drop = +v('p-drop');
    p.rh_inplace = +v('p-rh'); p.rh_handle = v('p-rhh') === '' ? null : +v('p-rhh'); p.default_ready = +v('p-ready');
    for (const [k, id] of [['pick_sc', 'p-picksc'], ['drop_sc', 'p-dropsc'], ['pick_lc', 'p-picklc'], ['drop_lc', 'p-droplc']]) p[k] = v(id) === '' ? null : +v(id);
    renderSummary(); renderValidation(); validateSoon();
  };
  $$('#e-name,#e-id,#e-note,[id^="p-"]', box).forEach(el => el.oninput = setP);
  bindSeq(box);
}
function seqBox(side) {
  const i = state.instance, seq = i['seq_' + side], types = side === 'sc' ? ['DS', 'LD'] : ['GI', 'GO'];
  const rc = seq.reduce((a, j) => a + (+j.r_c || 0), 0);
  const rows = seq.map((j, k) => {
    const canRH = j.type === 'LD' || j.type === 'GO';
    if (j.type === 'BK') return `<tr class="bk"><td class="k">${k + 1}</td><td>${esc(j.id)}</td><td>${'BK'}</td>
      <td colspan="3" class="small">크레인을 쓸 수 없는 시간: bay ${esc(j.bay)} → ${esc(j.to)} · ${esc(j.p)} s</td>
      <td class="num small">${j.a ?? ''}</td><td></td></tr>`;
    return `<tr class="${j.r_c > 0 ? 'rh' : ''}"><td class="k">${k + 1}</td>
      <td><input value="${esc(j.id)}" data-s="${side}" data-k="${k}" data-f="id" style="width:68px" aria-label="ID"></td>
      <td><select data-s="${side}" data-k="${k}" data-f="type" style="width:60px" aria-label="유형">${types.map(t => `<option${j.type === t ? ' selected' : ''}>${t}</option>`).join('')}</select></td>
      <td><input type="number" value="${j.bay}" data-s="${side}" data-k="${k}" data-f="bay" style="width:58px" aria-label="bay"></td>
      <td><input type="number" value="${j.r_c || 0}" min="0" data-s="${side}" data-k="${k}" data-f="r_c" style="width:46px"${canRH ? '' : ' disabled'} aria-label="rehandle 수"></td>
      <td><input value="${esc((j.rh_d || []).join(','))}" placeholder="${canRH && j.r_c ? '제자리' : ''}" data-s="${side}" data-k="${k}" data-f="rh_d" style="width:100%;min-width:72px"${canRH && j.r_c ? '' : ' disabled'} aria-label="rehandle 목적 bay"></td>
      <td><input type="number" step="any" min="0" value="${j.a ?? ''}" placeholder="기본" data-s="${side}" data-k="${k}" data-f="a" style="width:76px" aria-label="도착 시각"></td>
      <td><div class="mv"><button class="btn sm" data-mv="${side}:${k}:-1" title="위로" aria-label="위로">↑</button><button class="btn sm" data-mv="${side}:${k}:1" title="아래로" aria-label="아래로">↓</button>
        <button class="btn sm d" data-del="${side}:${k}" title="삭제" aria-label="삭제">×</button></div></td></tr>`;
  }).join('') || `<tr><td colspan="8" class="muted" style="padding:14px">작업이 없습니다.</td></tr>`;
  return `<div class="seqbox"><div class="seqbox-h"><span class="dot" style="background:var(--${side})"></span><b>${side.toUpperCase()}</b>
      <span class="muted small">${side === 'sc' ? '해측 · DS / LD' : '육측 · GI / GO'} · ${seq.filter(j => j.type !== 'BK').length}작업 · RH ${rc}</span>
      <span class="acts">${types.map(t => `<button class="btn sm" data-add="${side}:${t}">+ ${t}</button>`).join('')}</span></div>
    <div class="tblwrap"><table class="seq"><thead><tr><th>#</th><th>ID</th><th>유형</th><th>bay</th><th>r_c</th><th>rh_d</th><th>a (도착)</th><th></th></tr></thead>
    <tbody>${rows}</tbody></table></div></div>`;
}
function bindSeq(box) {
  const i = state.instance, again = () => { renderEditor(); renderSummary(); renderValidation(); validateSoon(); };
  $$('[data-s][data-f]', box).forEach(el => el.onchange = () => {
    const j = i['seq_' + el.dataset.s][+el.dataset.k], f = el.dataset.f;
    if (f === 'id') j.id = el.value.trim();
    else if (f === 'type') { j.type = el.value; if (j.type === 'DS' || j.type === 'GI') { j.r_c = 0; j.rh_d = null; } return again(); }
    else if (f === 'a') j.a = el.value === '' ? null : +el.value;
    else if (f === 'rh_d') { const v = el.value.split(/[,\s]+/).filter(x => x !== '').map(Number); j.rh_d = v.length ? v : null; }
    else if (f === 'r_c') { j.r_c = Math.max(0, +el.value || 0); if (j.rh_d && j.rh_d.length !== j.r_c) j.rh_d = null; return again(); }
    else j[f] = +el.value;
    renderSummary(); renderValidation(); validateSoon();
  });
  $$('[data-mv]', box).forEach(el => el.onclick = () => {
    const [side, k, dir] = el.dataset.mv.split(':'), seq = i['seq_' + side], a = +k, b = a + (+dir);
    if (b < 0 || b >= seq.length) return; [seq[a], seq[b]] = [seq[b], seq[a]]; again();
  });
  $$('[data-del]', box).forEach(el => el.onclick = () => { const [side, k] = el.dataset.del.split(':'); i['seq_' + side].splice(+k, 1); again(); });
  $$('[data-add]', box).forEach(el => el.onclick = () => {
    const [side, type] = el.dataset.add.split(':'), seq = i['seq_' + side];
    const used = new Set(i.seq_sc.concat(i.seq_lc).map(j => j.id));
    let n = 1; while (used.has(`${type}_${n}`)) n++;
    const job = {id: `${type}_${n}`, type, bay: Math.max(1, Math.round(i.block.n_bay / 2)), r_c: 0, rh_d: null, a: null};
    if (type === 'GO') { const as = seq.filter(j => j.type === 'GO' && j.a != null).map(j => +j.a); job.a = as.length ? Math.max(...as) + 10 : 0; }
    seq.push(job); again();
  });
}

// ---------------------------------------------------------------- 가져오기
function renderSource() {
  const body = $('#src-body', host); if (!body) return;
  ({sets: srcSets, saved: srcSaved, gen: srcGen, real: srcReal, ex: srcExample})[UI.src](body);
}
const loaded = (name, extra = '') => `<div class="msg ok"><b>불러왔습니다</b> ${esc(name)}${extra ? ' · ' + extra : ''} <a href="#/run/2" style="margin-left:8px">모델 고르기로</a></div>`;

// 실험 세트 (app/instance_sets.py)
async function srcSets(body) {
  if (!SETS.data) {
    body.innerHTML = '<div class="empty"><span class="spinner"></span> 세트를 불러오는 중…</div>';
    try {
      SETS.data = (await api('/api/instance_sets')).sets;
      SETS.data.sort((a, b) => (b.current ? 1 : 0) - (a.current ? 1 : 0));
      if (!SETS.set) SETS.set = (SETS.data.find(x => x.current && x.rows.length) || SETS.data[0] || {}).set || '';
    } catch (e) { body.innerHTML = '<div class="msg err">세트를 불러오지 못했습니다. 서버를 다시 켜 보세요.</div>'; return; }
  }
  if (UI.src !== 'sets') return;
  const d = SETS.data.find(x => x.set === SETS.set) || SETS.data[0];
  if (!d) { body.innerHTML = '<div class="empty">세트가 없습니다.</div>'; return; }
  SETS.set = d.set;
  const groups = [...new Set(d.rows.map(r => r.group))];
  if (SETS.filter && !groups.includes(SETS.filter)) SETS.filter = '';
  const rows = d.rows.filter(r => !SETS.filter || r.group === SETS.filter);
  const real = d.rows.some(r => r.date || /^(A\d\d) \d{4}-/.test(r.desc || ''));
  const when = r => r.date ? `${r.date} ${r.time || ''}` : ((/^(A\d\d) (\d{4}-\d\d-\d\d) (\d\d:\d\d)/.exec(r.desc || '') || []).slice(2, 4).join(' ') || '–');
  const blk = r => r.block || ((/^(A\d\d) /.exec(r.desc || '') || [])[1]) || '–';
  const cur = SETS.data.filter(x => x.current), ref = SETS.data.filter(x => !x.current);
  const chip = x => `<button class="chip${x.set === d.set ? ' on' : ''}" data-set="${esc(x.set)}">${esc(x.title)} <span class="muted">${x.rows.length}</span></button>`;
  const hasBk = d.rows.some(r => r.bk_share_sc != null), hasMain = d.rows.some(r => r.rho_sc_main != null);
  const nBusy = d.rows.filter(r => r.period === 'busy').length, nQuiet = d.rows.filter(r => r.period === 'quiet').length;
  body.innerHTML = `
    <div class="setbar"><span class="lab">지금 실험</span><div class="chips">${cur.map(chip).join('')}</div></div>
    <div class="setbar"><span class="lab">참고</span><div class="chips">${ref.map(chip).join('')}</div></div>
    ${d.current ? `<div class="exp"><b>지금 할 실험</b> ${esc(d.experiments || '')}${nBusy || nQuiet ? `<br>바쁜 달(2026-07~09) ${nBusy}구간 · 한가한 달 대조(2026-04~05) ${nQuiet}구간` : ''}
      <br><span class="muted">서버 일괄 실행: <code>run_rolling.py --set ${esc(d.set)} …</code> (SERVER.md 8절)</span></div>` : ''}
    <div class="setbar"><span class="lab">묶음</span><div class="chips">
      <button class="chip${!SETS.filter ? ' on' : ''}" data-sf="">전체 ${d.rows.length}</button>
      ${groups.map(g => { const lb = real ? ((d.rows.find(r => r.group === g) || {}).label || '') : '';
        return `<button class="chip${SETS.filter === g ? ' on' : ''}" data-sf="${esc(g)}" title="${esc(lb)}"><span class="ctag ${SET_TAG[g] || 'ext'}">${esc(g)}</span> ${real && lb ? esc(lb.replace(/^[^·]*· /, '')) + ' ' : ''}${d.rows.filter(r => r.group === g).length}</button>`; }).join('')}
      </div><button class="btn sm" id="btn-set-save" style="margin-left:auto">${SETS.filter ? esc(SETS.filter) + ' 묶음' : '전체'}을 인스턴스 목록에 저장</button></div>
    <div id="set-msg">${SETS.msg}</div>
    <div class="set-grid">
      <div>${rows.some(r => r.rho_peak_sc != null) ? `<div class="seg" style="margin-bottom:8px"><button data-axis="avg" class="${SETS.axis !== 'peak' ? 'on' : ''}">평균 부하</button><button data-axis="peak" class="${SETS.axis === 'peak' ? 'on' : ''}">가장 바쁜 1시간</button></div>` : ''}
        ${setPlot(rows, {peak: SETS.axis === 'peak', pick: SETS.pick})}
        <div class="hint">점 = 인스턴스 하나. 1 을 넘으면(점선 밖) 그 크레인은 일이 넘칩니다. 점이나 행을 누르면 불러옵니다.</div></div>
      <div class="scroll"><table class="tbl clickrows nowrap"><thead><tr><th>묶음</th><th>이름</th>${real ? '<th>날짜 · 시각</th><th>블록</th>' : ''}${nBusy || nQuiet ? '<th>기간</th>' : ''}
        <th class="num" title="DS · LD · GI · GO">작업</th><th class="num">RH 적하 / 반출</th>
        <th class="num" title="평균 부하 ρ${hasMain ? ' (본 작업만 → BK 포함)' : ''}">부하 SC / LC</th>${hasBk ? '<th class="num">쓸 수 없는 시간</th>' : ''}
        <th>시간별 도착</th>${real ? '<th class="num">실제 대기 / 작업</th>' : ''}</tr></thead>
        <tbody>${rows.map(r => `<tr data-sid="${esc(r.id)}" class="${SETS.pick === r.id ? 'on' : ''}" title="${esc(r.desc || '')}">
          <td><span class="ctag ${SET_TAG[r.group] || 'ext'}">${esc(r.group)}</span></td>
          <td>${real ? esc(r.key || '') : `${esc(r.label)} #${esc(String(r.key).split('_').pop())}`}</td>
          ${real ? `<td>${esc(when(r))}</td><td>${esc(blk(r))}</td>` : ''}
          ${nBusy || nQuiet ? `<td>${r.period ? `<span class="ptag ${esc(r.period)}">${r.period === 'busy' ? '바쁜 달' : '한가한 달'}</span>` : ''}</td>` : ''}
          <td class="num">${r.n_ds}·${r.n_ld}·${r.n_gi}·${r.n_go}</td><td class="num">${r.rh_ld} / ${r.rh_go}</td>
          <td class="num">${r.rho_sc_main != null ? `${r.rho_sc_main.toFixed(2)}→${r.rho_sc.toFixed(2)} / ${r.rho_lc_main.toFixed(2)}→${r.rho_lc.toFixed(2)}` : `${r.rho_sc.toFixed(2)} / ${r.rho_lc.toFixed(2)}`}</td>
          ${hasBk ? `<td class="num">${r.bk_share_sc == null ? '–' : `${Math.round(r.bk_share_sc * 100)} / ${Math.round(r.bk_share_lc * 100)}%`}</td>` : ''}
          <td>${setSpark(r)}</td>${real ? `<td class="num">${r.actual_wait == null || !r.jobs ? '–' : (r.actual_wait / r.jobs / 60).toFixed(1) + '분'}</td>` : ''}</tr>`).join('')}</tbody></table></div>
    </div>
    <div class="hint" style="margin-top:10px">${esc(d.note || '')} 출처: ${esc(d.source || '')}</div>`;
  $$('[data-set]', body).forEach(b => b.onclick = () => { SETS.set = b.dataset.set; SETS.filter = ''; SETS.pick = null; SETS.msg = ''; srcSets(body); });
  $$('[data-sf]', body).forEach(b => b.onclick = () => { SETS.filter = b.dataset.sf; srcSets(body); });
  $$('[data-axis]', body).forEach(b => b.onclick = () => { SETS.axis = b.dataset.axis; srcSets(body); });
  $$('[data-sid]', body).forEach(el => el.onclick = async () => {
    SETS.pick = el.dataset.sid;
    const r = await api(`/api/instance_sets/${encodeURIComponent(SETS.set)}/${encodeURIComponent(SETS.pick)}`);
    const row = d.rows.find(x => x.id === SETS.pick);
    SETS.msg = loaded(r.instance.name, esc(row ? (row.label || '') : ''));
    setInstance(r.instance, `실험 세트 ${d.title}`);
    srcSets(body); window.scrollTo({top: 0, behavior: 'smooth'});
  });
  $('#btn-set-save', body).onclick = async e => {
    e.target.disabled = true;
    try { const r = await post('/api/instance_sets/save', {set: SETS.set, group: SETS.filter});
      SETS.msg = `<div class="msg ok">${(r.saved_ids || []).length}개를 인스턴스 목록에 저장했습니다 (같은 내용은 한 번만).</div>`; SAVED.list = null; srcSets(body);
    } finally { e.target.disabled = false; }
  };
}

// 저장된 인스턴스
async function srcSaved(body) {
  if (!SAVED.list) { body.innerHTML = '<div class="empty"><span class="spinner"></span></div>'; SAVED.list = (await api('/api/instances')).instances || []; }
  if (UI.src !== 'saved') return;
  const q = SAVED.q.trim().toLowerCase();
  const list = SAVED.list.filter(i => !q || [i.name, i.id, i.note].some(v => String(v || '').toLowerCase().includes(q)));
  body.innerHTML = `<div class="listbar"><input type="search" id="saved-q" placeholder="이름 · 메모 검색" value="${esc(SAVED.q)}" aria-label="검색">
      <span class="muted small">${list.length} / ${SAVED.list.length}개</span></div>
    ${list.length ? `<div class="scroll"><table class="tbl clickrows"><thead><tr><th>이름</th><th class="num">작업</th><th class="num">RH</th><th class="num">bay</th><th class="num">실행</th><th>만든 때</th></tr></thead>
      <tbody>${list.map(i => `<tr data-iid="${esc(i.id)}"><td><b>${esc(i.name || i.id)}</b>${i.note ? `<div class="hint" style="margin:0">${esc(i.note.slice(0, 120))}</div>` : ''}</td>
        <td class="num">${i.num_jobs}</td><td class="num">${i.num_rehandles}</td><td class="num">${i.n_bay}</td><td class="num">${i.run_count || 0}</td>
        <td class="small muted">${stamp(i.created_at)}</td></tr>`).join('')}</tbody></table></div>`
      : `<div class="empty">${SAVED.list.length ? '검색과 맞는 인스턴스가 없습니다.' : '저장된 인스턴스가 없습니다. 실험 세트를 목록에 저장하거나, 실행할 때 \'인스턴스 저장\' 을 켜세요.'}</div>`}
    <div id="saved-msg"></div>`;
  const qi = $('#saved-q', body); qi.oninput = () => { SAVED.q = qi.value; srcSaved(body).then(() => { const n = $('#saved-q', body); n.focus(); n.setSelectionRange(n.value.length, n.value.length); }); };
  $$('[data-iid]', body).forEach(tr => tr.onclick = async () => {
    const {instance} = await api('/api/instances/' + tr.dataset.iid);
    setInstance(instance, '저장된 인스턴스'); $('#saved-msg', body).innerHTML = loaded(instance.name); window.scrollTo({top: 0, behavior: 'smooth'});
  });
}

// 무작위 생성
const GEN_FIELDS = [
  ['작업 수', [['gen-bays', '야드 bay 수', 30], ['gen-ds', 'DS (양하)', 3], ['gen-ld', 'LD (적하)', 2], ['gen-gi', 'GI (반입)', 2], ['gen-go', 'GO (반출)', 5]]],
  ['rehandle', [['gen-rhp-go', 'GO 발생 확률', 0.6], ['gen-rhp-ld', 'LD 발생 확률', 0.6], ['gen-rhmax', '최대 개수', 3], ['gen-mvp', '다른 bay 로 옮길 확률', 0.3], ['gen-span', '옮기는 거리 상한 (bay)', 6]]],
  ['트럭 도착 간격 (s)', [['gen-scgap', 'SC 내부 트럭 (DS·LD)', 10], ['gen-lcgap', 'LC 외부 트럭 (GI·GO)', 10], ['gen-burst', '몰림 크기 (대)', 3]]],
  ['만들기', [['gen-seed', '시드 (비우면 무작위)', ''], ['gen-count', '만들 개수', 1]]],
];
function srcGen(body) {
  const v = store.get('rw_gen', {});
  const val = (id, d) => v[id] ?? d;
  body.innerHTML = `<div class="row" style="margin-bottom:12px"><span class="muted small">보정값 채우기</span>
      <button class="btn sm" data-pre="">실데이터 보정값</button><button class="btn sm" data-pre="ld">적하 rehandle 실험값</button>
      <button class="btn sm" data-pre="rolling">롤링 실험값</button><button class="btn sm" data-pre="queue">대기열 있는 보정값</button></div>
    ${GEN_FIELDS.map(([t, fs]) => `<div class="formsec"><h4>${t}</h4><div class="grid gauto">
      ${fs.map(([id, l, d]) => `<div><label for="${id}">${l}</label><input id="${id}" type="number" step="any" value="${val(id, d)}"></div>`).join('')}
      ${t === 'rehandle' ? `<div><label for="gen-rhdist">개수 분포</label><select id="gen-rhdist"><option value="uniform">균등 (1~최대)</option><option value="data">실데이터 분포</option></select></div>
        <div><label for="gen-gobay">GO bay 위치</label><select id="gen-gobay"><option value="uniform">균등</option><option value="sea">바다 쪽에 몰림</option><option value="land">육지 쪽에 몰림</option></select></div>` : ''}
      ${t.startsWith('트럭') ? `<div><label for="gen-arrival">도착 방식</label><select id="gen-arrival"><option value="even">일정 간격</option><option value="poisson">무작위 (포아송)</option><option value="burst">몰려서 도착</option></select></div>` : ''}
      ${t === '만들기' ? `<div><label for="gen-name">이름 (선택)</label><input id="gen-name" placeholder="자동"></div>` : ''}
    </div></div>`).join('')}
    <div class="row" style="margin-top:16px"><button class="btn y" id="btn-gen-run">만들기</button>
      <span class="hint" style="margin:0">시간 파라미터(t̂ · 집기 · 놓기 · ρ · 안전 여유)는 지금 인스턴스 값을 씁니다. 2개 이상 만들면 인스턴스 목록에 저장됩니다.</span></div>
    <div id="gen-msg" style="margin-top:12px"></div>`;
  ['gen-rhdist', 'gen-gobay', 'gen-arrival'].forEach(id => { if (v[id]) $('#' + id, body).value = v[id]; });
  const save = () => { const o = {}; $$('input,select', body).forEach(el => { if (el.id) o[el.id] = el.value; }); store.set('rw_gen', o); };
  $$('input,select', body).forEach(el => el.addEventListener('change', save));
  $$('[data-pre]', body).forEach(b => b.onclick = async () => {
    const kind = b.dataset.pre, p = await api('/api/generator/preset' + (kind ? '?kind=' + kind : ''));
    const set = (id, x) => { const el = $('#' + id, body); if (el && x != null) el.value = x; };
    set('gen-bays', p.n_bay); set('gen-ds', p.n_ds); set('gen-ld', p.n_ld); set('gen-gi', p.n_gi); set('gen-go', p.n_go);
    set('gen-rhp-go', p.rh_prob_go); set('gen-rhp-ld', p.rh_prob_ld); set('gen-rhmax', p.rh_max); set('gen-rhdist', p.rh_dist);
    set('gen-mvp', p.rh_move_prob); set('gen-span', p.rh_move_span); set('gen-scgap', p.sc_gap); set('gen-lcgap', p.lc_gap);
    set('gen-arrival', p.arrival || 'even'); set('gen-burst', p.burst_size || 3); set('gen-gobay', p.go_bay || 'uniform');
    Object.assign(state.instance.params, p.params); save(); renderSummary();
    $('#gen-msg', body).innerHTML = `<div class="msg info"><b>${esc(b.textContent)}</b>을 채웠습니다. ${esc(p.note || '')} 시간 파라미터도 지금 인스턴스에 넣었습니다 (t̂ ${p.params.t_hat}, 집기/놓기 ${p.params.pick}/${p.params.drop}, ρ ${p.params.rh_inplace}).</div>`;
  });
  $('#btn-gen-run', body).onclick = async e => {
    const g = id => $('#' + id, body).value, count = Math.max(1, +g('gen-count') || 1);
    const req = {n_bay: +g('gen-bays') || 30, n_ds: +g('gen-ds') || 0, n_ld: +g('gen-ld') || 0, n_gi: +g('gen-gi') || 0, n_go: +g('gen-go') || 0,
      rh_prob_go: +g('gen-rhp-go'), rh_prob_ld: +g('gen-rhp-ld'), rh_dist: g('gen-rhdist'), rh_max: +g('gen-rhmax') || 0,
      rh_move_prob: +g('gen-mvp'), rh_move_span: +g('gen-span') || 1, sc_gap: +g('gen-scgap') || 0, lc_gap: +g('gen-lcgap') || 0,
      arrival: g('gen-arrival'), burst_size: +g('gen-burst') || 1, go_bay: g('gen-gobay'),
      seed: g('gen-seed') === '' ? null : +g('gen-seed'), count, name: g('gen-name').trim() || null, params: state.instance.params, save: count > 1};
    e.target.disabled = true;
    try {
      const res = await post('/api/generate', req), list = res.instances || [];
      if (!list.length) { $('#gen-msg', body).innerHTML = `<div class="msg err">만들지 못했습니다: ${esc(String(res.error || '').trim().split('\n').pop() || '알 수 없는 오류')}</div>`; return; }
      setInstance(list[0], '무작위 생성'); SAVED.list = null;
      $('#gen-msg', body).innerHTML = count === 1 ? loaded(list[0].name) : `<div class="msg ok">${list.length}개를 만들어 저장했습니다. 첫 번째를 불러왔습니다.</div>`;
      window.scrollTo({top: 0, behavior: 'smooth'});
    } finally { e.target.disabled = false; }
  };
}

// 실데이터 구간 (원본 CSV)
async function srcReal(body) {
  if (!REAL.status) {
    body.innerHTML = '<div class="empty"><span class="spinner"></span> 원본 데이터 확인 중…</div>';
    REAL.status = await api('/api/realdata/status');
  }
  if (UI.src !== 'real') return;
  const st = REAL.status;
  if (!st.available) { body.innerHTML = `<div class="msg warn">원본 CSV 를 찾지 못했습니다: <code>${esc(st.source_dir)}</code><br>연구 폴더 <code>data/</code> 에 원본 CSV 를 두거나 <code>python run_server.py --realdata 폴더</code> 로 지정하세요. 실험은 '실험 세트' 의 exp2026 을 쓰면 됩니다.</div>`; return; }
  if (!st.indexed) {
    body.innerHTML = '<div class="empty"><span class="spinner"></span> 처음 한 번 원본을 읽어 날짜별 색인을 만드는 중입니다 (수십 초)…</div>';
    const r = await post('/api/realdata/index', {});
    if (r.error) { body.innerHTML = `<div class="msg err">${esc(r.error)}</div>`; return; }
    REAL.status = Object.assign({}, st, r, {indexed: true});
  }
  const days = REAL.status.days || [];
  const f = REAL.form = REAL.form || {date: days.includes('2025-01-06') ? '2025-01-06' : days[0], block: 'A24', start: '09:00', min: 60,
    safety: REAL.status.default_safety_margin ?? 3, ldrh: 'auto', init: true, save: false};
  body.innerHTML = `<div id="real-cand"></div>
    <div class="formsec"><h4>날짜 · 블록 · 구간 <span class="note">${esc((REAL.status.files || []).join(', '))}</span></h4>
      <div class="grid gauto">
        <div><label for="r-date">날짜</label><select id="r-date">${days.map(d => `<option${d === f.date ? ' selected' : ''}>${d}</option>`).join('')}</select></div>
        <div style="grid-column:span 2"><label for="r-block">블록 (SC / LC 크레인)</label><select id="r-block"><option>불러오는 중…</option></select></div>
        <div><label for="r-ldrh">적하 rehandle</label><select id="r-ldrh"><option value="auto">자동 (기록 · 2/8 전은 추정)</option><option value="record">기록만</option><option value="none">넣지 않음</option></select></div>
      </div>
      <div id="r-hours" style="margin-top:12px"></div>
      <div class="grid gauto" style="margin-top:8px">
        <div><label for="r-start">구간 시작</label><input id="r-start" type="time" value="${f.start}"></div>
        <div><label for="r-min">길이 (분)</label><input id="r-min" type="number" value="${f.min}" min="10" step="10"></div>
        <div><label for="r-safety">안전 여유 (가정)</label><input id="r-safety" type="number" value="${f.safety}" min="0" step="1"></div>
        <div style="display:flex;align-items:flex-end"><label class="chk"><input type="checkbox" id="r-init"${f.init ? ' checked' : ''}> 기록상 시작 위치</label></div>
        <div style="display:flex;align-items:flex-end"><label class="chk"><input type="checkbox" id="r-save"${f.save ? ' checked' : ''}> 목록에 저장</label></div>
      </div>
      <div id="r-window" class="hint" style="margin-top:10px"></div>
      <div class="row" style="margin-top:12px"><button class="btn y" id="r-run">이 구간 가져오기</button></div>
      <div id="r-msg" style="margin-top:12px">${REAL.msg}</div></div>`;
  $('#r-ldrh', body).value = f.ldrh;
  const sync = () => { f.date = $('#r-date', body).value; f.block = $('#r-block', body).value || f.block; f.start = $('#r-start', body).value;
    f.min = +$('#r-min', body).value || 60; f.safety = +$('#r-safety', body).value; f.ldrh = $('#r-ldrh', body).value;
    f.init = $('#r-init', body).checked; f.save = $('#r-save', body).checked; };
  const loadDay = async () => {
    sync(); $('#r-block', body).innerHTML = '<option>불러오는 중…</option>';
    REAL.day = await api('/api/realdata/day?date=' + encodeURIComponent(f.date) + '&ld_rh=' + encodeURIComponent(f.ldrh));
    $('#r-block', body).innerHTML = (REAL.day.blocks || []).map(b => `<option value="${esc(b.block)}"${b.block === f.block ? ' selected' : ''}>${esc(b.block)} · ${b.sc}/${b.lc} · 본 작업 ${b.main} · RH GO ${b.go_rh} / LD ${b.ld_rh || 0} · bay ${b.n_bay}</option>`).join('')
      || '<option value="">이 날짜에 작업이 없습니다</option>';
    drawHours();
  };
  const drawHours = () => {
    sync();
    const b = (REAL.day && REAL.day.blocks || []).find(x => x.block === f.block);
    if (!b) { $('#r-hours', body).innerHTML = ''; return; }
    $('#r-hours', body).innerHTML = `<div class="legend" style="padding:0 0 2px"><span><i style="background:var(--ink-3)"></i>본 작업 / 시간</span><span><i style="background:var(--t-rh)"></i>rehandle / 시간</span><span>막대를 누르면 그 시각부터</span></div>${hoursSVG(b)}`;
    $$('#r-hours .hbar', body).forEach(el => el.onclick = () => { $('#r-start', body).value = String(el.dataset.h).padStart(2, '0') + ':00'; windowNote(); });
    windowNote();
  };
  const windowNote = () => {
    sync();
    const b = (REAL.day && REAL.day.blocks || []).find(x => x.block === f.block);
    const [hh, mm] = (f.start || '00:00').split(':').map(Number), t0 = hh * 60 + mm, t1 = Math.min(1440, t0 + f.min);
    const hm = t => String(Math.floor(t / 60)).padStart(2, '0') + ':' + String(t % 60).padStart(2, '0');
    if (!b) { $('#r-window', body).innerHTML = ''; return; }
    let sc = 0, lc = 0, rh = 0;
    b.hours.forEach((h, k) => { const ov = Math.max(0, Math.min(t1, (k + 1) * 60) - Math.max(t0, k * 60)) / 60; sc += h.sc * ov; lc += h.lc * ov; rh += ((h.go_rh || 0) + (h.ld_rh || 0)) * ov; });
    $('#r-window', body).innerHTML = `${esc(f.date)} ${hm(t0)} ~ ${hm(t1)} 에 시작한 작업 약 <b>${Math.round(sc + lc)}</b>개 (SC ${Math.round(sc)} / LC ${Math.round(lc)}) · rehandle 약 <b>${Math.round(rh)}</b>개.
      트럭 도착 a 는 ${hm(t0)} 를 0초로 잡습니다.${Math.round(sc + lc + rh) > 60 ? ' <span class="pill warn">큼</span> 협업 MIP 가 오래 걸릴 수 있습니다.' : ''}`;
  };
  $('#r-date', body).onchange = loadDay; $('#r-ldrh', body).onchange = loadDay; $('#r-block', body).onchange = drawHours;
  ['#r-start', '#r-min'].forEach(s => $(s, body).addEventListener('input', windowNote));
  $('#r-run', body).onclick = async e => {
    sync(); if (!f.block) return; e.target.disabled = true; $('#r-msg', body).innerHTML = '<span class="spinner"></span> 가져오는 중…';
    try {
      const r = await post('/api/realdata/build', {date: f.date, block: f.block, start: f.start || '09:00', minutes: f.min, safety_margin: f.safety,
        use_real_init: f.init, save: f.save, ld_rh: f.ldrh});
      if (r.error || !r.instance) { $('#r-msg', body).innerHTML = `<div class="msg err">가져오지 못했습니다: ${esc(String(r.error || '').trim().split('\n').pop())}</div>`; return; }
      setInstance(r.instance, `실데이터 ${f.date} ${f.block} ${f.start} +${f.min}분`); if (f.save) SAVED.list = null;
      const rep = (r.meta || {}).report || {}, act = (r.meta || {}).actual || {};
      REAL.msg = loaded(r.instance.name, `rehandle GO ${rep.go_rh || 0} · LD ${rep.ld_rh || 0} · 실제 Σ 트럭 대기 ${fmt(act.truck_wait_sum)} s`);
      $('#r-msg', body).innerHTML = REAL.msg; window.scrollTo({top: 0, behavior: 'smooth'});
    } finally { e.target.disabled = false; }
  };
  await loadDay();
  realCandidates($('#real-cand', body));
}
async function realCandidates(box) {
  if (!REAL.cand) { try { REAL.cand = await api('/api/realdata/candidates'); } catch (e) { return; } }
  const d = REAL.cand; if (!d.available || !d.rows.length) { box.innerHTML = ''; return; }
  const tags = [...new Set(d.rows.map(r => r.tag))], rows = d.rows.filter(r => !REAL.candFilter || r.tag === REAL.candFilter);
  box.innerHTML = `<details class="fold" style="margin-bottom:14px"><summary>추천 실험 구간 <span class="note">${d.rows.length}개 · 행을 누르면 그 60분을 바로 가져옵니다</span></summary>
    <div class="setbar" style="margin-top:10px"><div class="chips"><button class="chip${!REAL.candFilter ? ' on' : ''}" data-cf="">전체</button>
      ${tags.map(t => `<button class="chip${REAL.candFilter === t ? ' on' : ''}" data-cf="${t}"><span class="ctag ${t}">${t}</span> ${d.rows.filter(r => r.tag === t).length}</button>`).join('')}</div></div>
    <div class="scroll"><table class="tbl clickrows"><thead><tr><th>묶음</th><th>날짜</th><th>블록</th><th>시각</th><th class="num">GO·GI·SC</th><th class="num">GO RH</th><th class="num">GO 대기</th><th class="num">SC 가동</th></tr></thead>
    <tbody>${rows.map(r => { const k = `${r.day}|${r.block}|${r.start}`;
      return `<tr data-ck="${esc(k)}" class="${REAL.candPick === k ? 'on' : ''}"><td><span class="ctag ${r.tag}">${r.tag}</span></td><td>${r.day}</td><td>${esc(r.block)}</td><td>${r.start}</td>
        <td class="num">${r.n_go} · ${r.n_gi} · ${r.n_sc_main}</td><td class="num">${r.go_rh}</td>
        <td class="num">${r.go_wait_med_min == null ? '–' : r.go_wait_med_min.toFixed(0) + '분'}</td><td class="num">${r.sc_busy == null ? '–' : Math.round(r.sc_busy * 100) + '%'}</td></tr>`; }).join('')}</tbody></table></div></details>`;
  const det = $('details', box); if (REAL.candOpen) det.open = true; det.ontoggle = () => REAL.candOpen = det.open;
  $$('[data-cf]', box).forEach(b => b.onclick = () => { REAL.candFilter = b.dataset.cf; realCandidates(box); });
  $$('[data-ck]', box).forEach(tr => tr.onclick = async () => {
    const [day, block, start] = tr.dataset.ck.split('|'); REAL.candPick = tr.dataset.ck;
    Object.assign(REAL.form, {date: day, block, start, min: 60});
    const body = $('#src-body', host); await srcReal(body); $('#r-run', body).click();
  });
}

// 예제 · JSON
function srcExample(body) {
  body.innerHTML = `<div class="example">
      <button class="excard" data-ex="default"><b>Toy 12작업</b><span>노트북에 들어 있던 기본 인스턴스. 모든 모델이 금방 풀립니다.</span></button>
      <button class="excard" data-ex="small"><b>소형 5작업</b><span>솔버 연결을 확인할 때.</span></button></div>
    <div class="formsec" style="margin-top:18px"><h4>JSON 붙여넣기 <span class="note">인스턴스 JSON 을 붙여 넣고 적용하면 그대로 불러옵니다</span></h4>
      <textarea id="json-in" rows="10" spellcheck="false" aria-label="인스턴스 JSON"></textarea>
      <div class="row" style="margin-top:8px"><button class="btn" id="json-fill">지금 인스턴스로 채우기</button><button class="btn y" id="json-apply">적용</button></div>
      <div id="json-msg" style="margin-top:10px"></div></div>`;
  $$('[data-ex]', body).forEach(b => b.onclick = () => {
    const ex = b.dataset.ex === 'default' ? state.config.default_instance : state.config.small_instance;
    setInstance(ex, '예제'); $('#json-msg', body).innerHTML = loaded(ex.name); window.scrollTo({top: 0, behavior: 'smooth'});
  });
  $('#json-fill', body).onclick = () => { $('#json-in', body).value = JSON.stringify(state.instance, null, 2); };
  $('#json-apply', body).onclick = () => {
    try { const o = JSON.parse($('#json-in', body).value); setInstance(o, 'JSON'); $('#json-msg', body).innerHTML = loaded(o.name || o.id || ''); }
    catch (e) { $('#json-msg', body).innerHTML = `<div class="msg err">JSON 을 읽지 못했습니다: ${esc(e.message)}</div>`; }
  };
}
