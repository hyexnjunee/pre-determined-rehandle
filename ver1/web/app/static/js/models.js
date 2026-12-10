// 실행 ② 모델: 정적 / 롤링 묶음 · 옵션(바꾼 것만 표시) · 오른쪽 실행 설정 (공통 설정: AGV 정보 H · 롤링 작업 갱신을 한 번에)
import {$, $$, esc, state, store, on, ROLE_LABEL, OBJ_LABEL, METHOD_GROUPS, BK_LABEL} from './core.js';
import {instFacts} from './instance.js';
import {startRun} from './run.js';

const OPTS = {};          // {method: {option: value}} — 화면을 다시 그려도 유지
const OPEN = new Set();   // 옵션을 펼친 모델
let host = null;

// 옵션 라벨: "이름 (단위, 설명) — 더 긴 설명" → 이름 (단위) + 아래 작은 설명
function splitLabel(s) {
  let [main, ...rest] = String(s || '').split(' — ');
  let hint = rest.join(' — ');
  const m = main.match(/^(.*?)\s*\(([^()]*)\)\s*$/);
  if (m && m[2].length > 8) {
    const parts = m[2].split(/,\s*/), unit = parts[0].length <= 4 ? parts.shift() : '';
    main = m[1] + (unit ? ` (${unit})` : '');
    hint = [parts.join(', '), hint].filter(Boolean).join(' — ');
  }
  return {main, hint};
}
const optVal = (m, k) => (OPTS[m.key] && k in OPTS[m.key]) ? OPTS[m.key][k] : m.options[k].default;
const changed = (m, k) => { const o = m.options[k], v = optVal(m, k);
  return o.type === 'checkbox' ? !!v !== !!o.default : (o.type === 'select' ? String(v) !== String(o.default) : Number(v) !== Number(o.default)); };
const nChanged = m => Object.keys(m.options || {}).filter(k => changed(m, k)).length;
export function collectOptions() {
  const out = {};
  state.config.methods.forEach(m => { out[m.key] = {}; Object.keys(m.options || {}).forEach(k => out[m.key][k] = optVal(m, k)); });
  return out;
}

// ---------------------------------------------------------------- 공통 설정 (2026-12-01): 누르면 해당하는 모든 모델의 옵션을 한 번에 바꾼다
//  · AGV 정보를 미리 아는 시간 H: 정적 모델은 ld_lookahead_min, 롤링 모델은 agv_info_min (비교군처럼 이 옵션이 없는 모델은 그대로)
//  · 롤링 작업 갱신: replan_mode · replan_interval_min ('event' = 새 정보마다, 숫자 = 그 분 간격으로 한꺼번에)
const H_PRESETS = [30, 45, 60, 90, 120];
const REPLAN_PRESETS = ['event', 30, 45, 60, 90, 120];
const EVENT_MODE = '새 정보마다', PERIODIC_MODE = '일정 간격';
const hKey = m => ['agv_info_min', 'ld_lookahead_min'].find(k => m.options && k in m.options);
const hMethods = () => state.config.methods.filter(hKey);
const rollMethods = () => state.config.methods.filter(m => m.options && 'replan_mode' in m.options);
const same = vs => (vs.length && vs.every(v => v === vs[0])) ? vs[0] : null;       // 모두 같으면 그 값, 아니면 null
const commonH = () => same(hMethods().map(m => Number(optVal(m, hKey(m)))));
const replanOf = m => String(optVal(m, 'replan_mode')) === PERIODIC_MODE ? Number(optVal(m, 'replan_interval_min')) : 'event';
const commonReplan = () => same(rollMethods().map(replanOf));
function setCommonH(v) { hMethods().forEach(m => { (OPTS[m.key] = OPTS[m.key] || {})[hKey(m)] = v; }); }
function setCommonReplan(v) {
  rollMethods().forEach(m => { const o = OPTS[m.key] = OPTS[m.key] || {};
    if (v === 'event') { o.replan_mode = EVENT_MODE; delete o.replan_interval_min; } else { o.replan_mode = PERIODIC_MODE; o.replan_interval_min = v; } });
}
function commonHTML() {
  const h = commonH(), rp = commonReplan(), nh = hMethods().length, nr = rollMethods().length;
  const chip = (attr, v, on, text) => `<button type="button" class="chip${on ? ' on' : ''}" ${attr}="${v}" aria-pressed="${on}">${text}</button>`;
  const other = (v, unit) => v == null ? '<span class="chg">모델마다 다름</span>' : `<span class="chg">지금 ${esc(v)}${unit}</span>`;
  return `${nh ? `<div><span class="lbl" id="rs-h-l">AGV 정보를 미리 아는 시간 H <span class="muted">(모든 모델 공통)</span></span>
      <div class="chips" role="group" aria-labelledby="rs-h-l">${H_PRESETS.map(v => chip('data-ch', v, h === v, v + '분')).join('')}
        ${h == null || !H_PRESETS.includes(h) ? other(h, '분') : ''}</div>
      <div class="hint">적하 rehandle 을 AGV 도착 H분 전부터 할 수 있다. 롤링은 AGV 작업을 H분 전에 알게 된다. 누르면 모델 ${nh}개에 한 번에 적용.</div></div>` : ''}
    ${nr ? `<div><span class="lbl" id="rs-rp-l">롤링 작업 갱신 <span class="muted">(롤링 모델 공통)</span></span>
      <div class="chips" role="group" aria-labelledby="rs-rp-l">${REPLAN_PRESETS.map(v => chip('data-cr', v, rp === v, v === 'event' ? '작업 갱신마다' : v + '분')).join('')}
        ${rp == null || !REPLAN_PRESETS.includes(rp) ? other(rp, '분') : ''}</div>
      <div class="hint">작업 갱신마다 = 새 정보(트럭 도착 · AGV 정보)가 들어올 때마다 다시 계획. 30분 = 30분마다 그 사이 들어온 작업을 한꺼번에 반영. 롤링 모델 ${nr}개에 적용.</div></div>` : ''}`;
}

export function renderModelStep(el) {
  host = el;
  host.innerHTML = `<div class="models-layout"><div id="mlists"></div><aside class="runset" id="runset"></aside></div>`;
  renderLists(); renderRunset();
}
on('validated', () => { if (host && document.body.contains(host)) { renderRunset(); renderLists(); } });

function renderLists() {
  const ms = state.config.methods, box = $('#mlists', host);
  const row = m => {
    const entries = Object.entries(m.options || {}), on = state.selected.has(m.key), open = OPEN.has(m.key), n = nChanged(m);
    const prob = ((state.compat || {})[m.key] || {}).problems || [];
    const fields = entries.filter(([, o]) => o.type !== 'checkbox').map(([k, o]) => {
      const {main, hint} = splitLabel(o.label || k), id = `o-${m.key}-${k}`, v = optVal(m, k);
      const input = o.type === 'select'
        ? `<select id="${id}" data-o="${m.key}" data-k="${k}">${(o.choices || []).map(c => `<option value="${esc(c)}"${String(c) === String(v) ? ' selected' : ''}>${esc(c)}</option>`).join('')}</select>`
        : `<input id="${id}" type="number" step="any" value="${esc(v)}" data-o="${m.key}" data-k="${k}">`;
      return `<div class="optfield${changed(m, k) ? ' changed' : ''}"><label for="${id}">${esc(main)}</label>${input}${hint ? `<div class="hint">${esc(hint)}</div>` : ''}</div>`;
    }).join('');
    const checks = entries.filter(([, o]) => o.type === 'checkbox').map(([k, o]) => {
      const {main, hint} = splitLabel(o.label || k);
      return `<label class="chk${changed(m, k) ? ' changed' : ''}" title="${esc(hint)}"><input type="checkbox" data-o="${m.key}" data-k="${k}"${optVal(m, k) ? ' checked' : ''}> ${esc(main)}</label>`;
    }).join('');
    return `<div class="mrow${on ? ' on' : ''}${m.available ? '' : ' off'}">
      <input type="checkbox" id="mk-${m.key}" data-m="${m.key}"${on ? ' checked' : ''}${m.available ? '' : ' disabled'}>
      <label class="nm" for="mk-${m.key}">${esc(m.label)}</label>
      <div class="side-r"><span class="tag">${ROLE_LABEL[m.role] || m.role || '모델'}</span>
        ${entries.length ? `<button class="optbtn" type="button" data-ob="${m.key}" aria-expanded="${open}">${n ? `<span class="chg">${n}개 바꿈</span>` : ''}${open ? '옵션 접기 ▴' : '옵션 ▾'}</button>` : ''}</div>
      <p class="ds">${esc(m.description)}</p>
      ${m.available ? '' : `<div class="ds"><span class="pill err">쓸 수 없음</span> ${esc(m.unavailable_reason || '')}</div>`}
      ${on && prob.length ? `<div class="ds"><span class="pill warn">건너뜀</span> ${esc(prob.join(' / '))}</div>` : ''}
      ${open ? `<div class="opts">${fields ? `<div class="optgrid">${fields}</div>` : ''}${checks ? `<div class="optchecks">${checks}</div>` : ''}
        <div class="hint" style="margin-top:10px">${esc(m.solver)}${n ? ` · <button class="linkbtn" data-reset="${m.key}">기본값으로</button>` : ''}</div></div>` : ''}
    </div>`;
  };
  box.innerHTML = METHOD_GROUPS.map(g => {
    const list = ms.filter(g.test); if (!list.length) return '';
    const n = list.filter(m => state.selected.has(m.key)).length;
    return `<div class="mgroup"><div class="mgroup-h"><h3>${esc(g.title)}</h3><span class="note">${esc(g.note)} · ${n} / ${list.length} 고름</span>
      <span class="acts"><button class="btn sm" data-gall="${g.key}">모두 고르기</button><button class="btn sm" data-gnone="${g.key}">모두 풀기</button></span></div>
      <div class="mlist">${list.map(row).join('')}</div></div>`;
  }).join('') + `<details class="fold" style="margin-top:6px"><summary>웹이 노트북의 어디를 바꿔 넣는지 <span class="note">노트북 폴더 <code>${esc(state.config.notebook_dir || '')}</code></span></summary>
    <div class="msg info" style="margin-top:10px">모델은 노트북에서 고치면 됩니다. 웹은 실행할 때마다 노트북을 읽어 데이터 셀(<code>N_BAY</code>, <code>Seq_SC</code>, <code>Seq_LC</code>),
      파라미터 셀(<code>t_hat</code> <code>pick</code> <code>drop</code> <code>rh_inplace</code> <code>OBJ</code> …), 솔브 셀(<code>model.optimize()</code>)만 바꿔 넣습니다.</div></details>`;
  const keep = () => { const y = window.scrollY; renderLists(); renderRunset(); window.scrollTo(0, y); };
  $$('[data-m]', box).forEach(el => el.onchange = () => { el.checked ? state.selected.add(el.dataset.m) : state.selected.delete(el.dataset.m); store.set('rw_sel', [...state.selected]); keep(); });
  $$('[data-ob]', box).forEach(b => b.onclick = () => { OPEN.has(b.dataset.ob) ? OPEN.delete(b.dataset.ob) : OPEN.add(b.dataset.ob); keep(); });
  $$('[data-reset]', box).forEach(b => b.onclick = () => { delete OPTS[b.dataset.reset]; keep(); });
  $$('[data-o]', box).forEach(el => el.addEventListener(el.type === 'checkbox' || el.tagName === 'SELECT' ? 'change' : 'change', () => {
    const m = state.config.methods.find(x => x.key === el.dataset.o), o = m.options[el.dataset.k];
    (OPTS[m.key] = OPTS[m.key] || {})[el.dataset.k] = el.type === 'checkbox' ? el.checked : (o.type === 'select' ? el.value : +el.value);
    keep();
  }));
  const pick = (gk, v) => { const g = METHOD_GROUPS.find(x => x.key === gk);
    state.config.methods.filter(g.test).filter(m => m.available).forEach(m => v ? state.selected.add(m.key) : state.selected.delete(m.key));
    store.set('rw_sel', [...state.selected]); keep(); };
  $$('[data-gall]', box).forEach(b => b.onclick = () => pick(b.dataset.gall, true));
  $$('[data-gnone]', box).forEach(b => b.onclick = () => pick(b.dataset.gnone, false));
}

function renderRunset() {
  const box = $('#runset', host); if (!box) return;
  const f = instFacts(state.instance), v = state.validation || {errors: [], warnings: []};
  const n = state.selected.size, bk = store.get('rw_bk', 'both'), times = f.bk && bk === 'both' ? 2 : 1;
  const L = state.config.limits || {};
  const prev = {label: $('#rs-label', box)?.value ?? store.get('rw_label', ''), owner: $('#rs-owner', box)?.value ?? store.get('rw_owner', '')};
  box.innerHTML = `<div class="panel"><div class="panel-h"><h2>실행 설정</h2></div><div class="panel-b">
    <div><label for="rs-label">실험 이름</label><input id="rs-label" value="${esc(prev.label)}" placeholder="결과 보관함에서 이 이름으로 찾습니다"></div>
    <div><label for="rs-owner">실행자</label><input id="rs-owner" value="${esc(prev.owner)}" placeholder="이름"></div>
    <div><label for="rs-obj">목적함수 <span class="muted">(모든 모델 공통)</span></label><select id="rs-obj">
      ${Object.entries({truck_wait: '모든 트럭 대기 합 (DS·LD·GI·GO)', makespan: 'makespan', go_wait: 'GO 트럭 대기 합만'}).map(([k, t]) => `<option value="${k}"${state.objective === k ? ' selected' : ''}>${t} 최소화</option>`).join('')}</select></div>
    ${commonHTML()}
    ${f.bk ? `<div><label for="rs-bk">크레인을 쓸 수 없는 시간 BK <span class="muted">(이 인스턴스 ${f.bk}개)</span></label><select id="rs-bk">
      <option value="both"${bk === 'both' ? ' selected' : ''}>둘 다 돌려 나란히 보기</option><option value="bk"${bk === 'bk' ? ' selected' : ''}>BK 포함만</option>
      <option value="main"${bk === 'main' ? ' selected' : ''}>본 작업만 (BK 를 뺀 같은 인스턴스)</option></select>
      <div class="hint">본 작업만 = 같은 인스턴스에서 BK 만 뺌 (크레인 시작 위치 · 준비 시각 같음)</div></div>` : ''}
    <div class="row"><label class="chk"><input type="checkbox" id="rs-save"${store.get('rw_save', true) ? ' checked' : ''}> 결과 저장</label>
      <label class="chk"><input type="checkbox" id="rs-saveinst"${store.get('rw_saveinst', false) ? ' checked' : ''}> 인스턴스 저장</label></div>
    <div class="sum"><b>${esc(state.instance.name || state.instance.id)}</b> · 본 작업 ${f.main} · rehandle ${f.rh}${f.bk ? ` · BK ${f.bk}` : ''}<br>
      모델 <b>${n}</b>개${times > 1 ? ` × BK 포함 · 본 작업만 = 실행 <b>${n * 2}</b>번` : ''}</div>
    ${v.errors.length ? `<div class="msg err" style="margin:0">인스턴스에 오류가 있습니다. ① 단계에서 고치세요.</div>` : ''}
    ${state.run && state.run.active ? `<div class="msg warn" style="margin:0">지금 실행이 끝나지 않았습니다. <a href="#/run/3">진행 보기</a></div>` : ''}
    <button class="btn y lg" id="rs-run"${!n || v.errors.length || (state.run && state.run.active) ? ' disabled' : ''}>실행</button>
    <div class="hint" style="margin:0">자원 제한: 스레드 기본 ${L.default_threads ?? '–'} · 상한 ${L.max_threads ?? '–'} (머신 ${L.cpu_count ?? '–'}) · 한 모델 최대 ${L.max_time_limit ?? '–'}초.
      공용 서버는 한 번에 한 실험씩 순서대로 돌립니다.</div>
  </div></div>`;
  const remember = () => { store.set('rw_label', $('#rs-label', box).value); store.set('rw_owner', $('#rs-owner', box).value);
    store.set('rw_save', $('#rs-save', box).checked); store.set('rw_saveinst', $('#rs-saveinst', box).checked);
    if ($('#rs-bk', box)) store.set('rw_bk', $('#rs-bk', box).value); state.objective = $('#rs-obj', box).value; };
  $$('input,select', box).forEach(el => el.addEventListener('change', () => { remember(); if (el.id === 'rs-bk') renderRunset(); }));
  $('#rs-label', box).addEventListener('input', remember);
  const applyCommon = fn => { remember(); fn(); const y = window.scrollY; renderLists(); renderRunset(); window.scrollTo(0, y); };
  $$('[data-ch]', box).forEach(b => b.onclick = () => applyCommon(() => setCommonH(+b.dataset.ch)));
  $$('[data-cr]', box).forEach(b => b.onclick = () => applyCommon(() => setCommonReplan(b.dataset.cr === 'event' ? 'event' : +b.dataset.cr)));
  $('#rs-run', box).onclick = () => {
    remember();
    const label = $('#rs-label', box).value.trim();
    if (!label) { $('#rs-label', box).focus(); $('#rs-label', box).setAttribute('aria-invalid', 'true');
      $('#rs-label', box).insertAdjacentHTML('afterend', '<div class="hint" style="color:var(--err)">실험 이름을 적어 주세요. 결과 보관함에서 이 이름으로 찾습니다.</div>'); return; }
    const order = state.config.methods.map(m => m.key);
    startRun({instance: state.instance, methods: [...state.selected].sort((a, b) => order.indexOf(a) - order.indexOf(b)),
      options: collectOptions(), objective: state.objective, save_result: $('#rs-save', box).checked, save_instance: $('#rs-saveinst', box).checked,
      label, owner: $('#rs-owner', box).value, bk_mode: $('#rs-bk', box) ? $('#rs-bk', box).value : 'bk'});
  };
}
export const objLabel = k => OBJ_LABEL[k] || k;
export {BK_LABEL};
