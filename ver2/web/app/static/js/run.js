// 실행 ③ 결과 + 실행 시작 · 진행 폴링 · 단계 표시줄
import {$, $$, api, post, esc, fmt, state, go, emit, rkeyLabel, statusPill, OBJ_LABEL, BK_LABEL} from './core.js';
import {mountResults, resetResultUI} from './resultview.js';
import {instFacts} from './instance.js';

let host = null;

// ---------------------------------------------------------------- 단계 표시줄 (bay 눈금 위의 세 자리)
export function stepperHTML(step) {
  const i = state.instance, f = i ? instFacts(i) : null, r = state.run;
  const s1 = f ? `${i.name || i.id}` : '';
  const s1b = f ? `본 작업 ${f.main} · rehandle ${f.rh}${f.bk ? ` · BK ${f.bk}` : ''}` : '';
  const s2 = `모델 ${state.selected.size}개 고름`;
  const s3 = !r ? '아직 실행하지 않음' : r.active ? `실행 중 ${r.snap ? `${r.snap.progress}/${r.snap.total}` : ''}` :
    ({done: '끝남', error: '실패', cancelled: '취소됨'}[r.status] || '끝남') + ` · ${r.label || ''}`;
  const stop = (n, t, s, sb = '') => `<button class="stop${step === n ? ' on' : ''}${step > n ? ' done' : ''}" data-step="${n}" aria-current="${step === n ? 'step' : 'false'}">
    <span class="pin">${n}</span><span class="t">${t}</span><span class="s">${esc(s)}</span>${sb ? `<span class="s">${esc(sb)}</span>` : ''}</button>`;
  return `<nav class="stepper" aria-label="실행 단계"><div class="track">${stop(1, '인스턴스', s1, s1b)}${stop(2, '모델', s2)}${stop(3, '결과', s3)}</div></nav>`;
}
export function bindStepper(el) { $$('[data-step]', el).forEach(b => b.onclick = () => go('#/run/' + b.dataset.step)); }

// ---------------------------------------------------------------- 실행
export async function startRun(payload) {
  const res = await post('/api/run', payload);
  if (!res.run_id) { alert('실행을 시작하지 못했습니다: ' + (res.error || '')); return; }
  resetResultUI();
  state.run = {id: res.run_id, active: true, status: 'queued', label: payload.label, objective: payload.objective, instance: JSON.parse(JSON.stringify(payload.instance)),
    results: [], logs: {}, figures: {}, logOffset: 0, console: '', snap: null, saved: false};
  emit('run');
  go('#/run/3');
  poll(res.run_id);
}
async function poll(id) {
  const r = state.run; if (!r || r.id !== id) return;
  let snap;
  try { snap = await api(`/api/jobs/${id}?log_from=${r.logOffset || 0}&res_from=${r.results.length}`); }
  catch (e) { return setTimeout(() => poll(id), 2000); }
  if (snap.error === 'unknown' || !snap.run_id) { r.active = false; r.status = 'error'; r.error = '서버에서 이 실행을 찾지 못했습니다 (서버가 다시 켜졌을 수 있습니다).'; renderParts(true); return; }
  if (snap.log_offset != null) r.logOffset = snap.log_offset;
  if (snap.live_chunk) { r.console += snap.live_chunk; if (r.console.length > 400000) r.console = r.console.slice(-300000); }
  const fresh = snap.results || [];
  if (!snap.results_from) { r.results = fresh; r.logs = snap.logs || {}; r.figures = snap.figures || {}; }
  else if (fresh.length) { r.results = r.results.concat(fresh); Object.assign(r.logs, snap.logs || {}); Object.assign(r.figures, snap.figures || {}); }
  r.snap = snap; r.status = snap.status; r.saved = snap.saved; r.error = snap.error;
  const done = ['done', 'error', 'cancelled'].includes(snap.status);
  r.active = !done;
  renderParts(fresh.length > 0 || done, snap.live_chunk);
  if (done) emit('run');
  else setTimeout(() => poll(id), document.hidden ? 3000 : 700);
}

// ---------------------------------------------------------------- ③ 화면
export function renderRunStep(el) {
  host = el;
  const r = state.run;
  if (!r) {
    host.innerHTML = `<div class="panel"><div class="empty">아직 이 화면에서 실행한 실험이 없습니다.<br>
      <a class="btn y" href="#/run/2" style="margin-top:12px">② 모델 고르고 실행하기</a>
      <a class="btn" href="#/results" style="margin-top:12px;margin-left:6px">결과 보관함 보기</a></div></div>`;
    return;
  }
  host.innerHTML = `<section class="panel" id="run-prog"></section><div id="run-res"></div>`;
  renderParts(true);
}
function renderParts(resultsToo, chunk) {
  if (!host || !document.body.contains(host) || !$('#run-prog', host)) { emit('run-tick'); return; }
  const r = state.run, s = r.snap || {};
  const plan = s.methods || [];
  const doneKeys = new Map(r.results.map(x => [x.method, x]));
  const items = plan.map((k, idx) => {
    const res = doneKeys.get(k);
    const st = res ? (String(res.status).match(/ERROR|SKIP/) ? 'err' : 'done') : (r.active && s.current === k ? 'run' : '');
    return `<div class="it ${st}"><span class="sq"></span><span class="nm">${esc(rkeyLabel(k))}</span>
      <span class="st">${res ? (st === 'err' ? esc(res.status) : `대기 ${fmt((res.metrics || {}).truck_wait_sum)}`) : st === 'run' ? '실행 중' : '기다림'}</span></div>`;
  }).join('');
  const pctDone = s.total ? Math.round(100 * (s.progress || 0) / s.total) : 0;
  const head = r.active
    ? (s.status === 'queued' ? `<span class="spinner"></span> 차례를 기다리는 중${s.queue_position > 1 ? ` (앞에 ${s.queue_position - 1}건)` : ''}`
      : s.cancel_requested ? '<span class="spinner"></span> 취소하는 중…' : `<span class="spinner"></span> ${esc(rkeyLabel(s.current || ''))} 실행 중`)
    : r.status === 'error' ? '<span class="pill err">실패</span>' : r.status === 'cancelled' ? '<span class="pill warn">취소됨</span> 끝난 모델까지는 남았습니다' : '<span class="pill ok">끝남</span>';
  const prog = $('#run-prog', host);
  const openConsole = prog.querySelector('details') ? prog.querySelector('details').open : false;
  prog.innerHTML = `<div class="panel-h"><h2>${esc(r.label || r.id)}</h2><span class="note">${head}</span>
      <div class="acts">${r.active ? `<button class="btn dd sm" id="btn-cancel"${s.cancel_requested ? ' disabled' : ''}>취소</button>` : ''}
        ${!r.active && r.saved ? `<a class="btn sm" href="#/results/${esc(r.id)}">보관함에서 열기</a><a class="btn sm" href="/api/runs/${esc(r.id)}/schedule.csv">스케줄 CSV</a>` : ''}
        ${!r.active && !r.saved && r.results.length ? '<span class="muted small">저장하지 않은 실행</span>' : ''}</div></div>
    <div class="panel-b">
      <div class="bar" role="progressbar" aria-valuenow="${pctDone}" aria-valuemin="0" aria-valuemax="100"><i style="width:${pctDone}%"></i></div>
      <div class="prog">${items}</div>
      ${(s.limit_notes || []).length ? `<div class="msg warn" style="margin-top:12px">${s.limit_notes.map(esc).join('<br>')}</div>` : ''}
      ${r.error ? `<div class="msg err" style="margin-top:12px"><b>실행 오류</b><pre style="white-space:pre-wrap;font:12px/1.5 var(--mono);margin:6px 0 0">${esc(r.error)}</pre></div>` : ''}
      <details class="fold" style="margin-top:14px"${openConsole ? ' open' : ''}><summary>실행 콘솔 <span class="note">노트북 · 솔버 출력</span></summary>
        <pre class="log" id="console" style="margin-top:10px">${esc(r.console || '(아직 출력 없음)')}</pre></details>
    </div>`;
  const pre = $('#console', prog); pre.scrollTop = pre.scrollHeight;
  const c = $('#btn-cancel', prog);
  if (c) c.onclick = async () => { if (!confirm('실행을 취소할까요? 지금까지 끝난 모델의 결과는 남습니다.')) return; c.disabled = true; await post(`/api/jobs/${r.id}/cancel`, {}); };
  if (resultsToo) {
    const inst = r.instance || {};
    mountResults($('#run-res', host), {instance: inst, results: r.results, logs: r.logs, figures: r.figures, runId: r.saved ? r.id : null,
      actual: (inst.meta || {}).actual, objectiveLabel: '목적함수: ' + (OBJ_LABEL[r.objective] || r.objective || ''),
      emptyHTML: '<div class="panel"><div class="empty">첫 모델이 끝나면 여기에 결과가 나옵니다.</div></div>'});
  }
  emit('run-tick');
}
