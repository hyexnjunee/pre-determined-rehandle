// 공통: 상태 · 서버 호출 · 표시 형식 · 상수 (새 화면 2026-11-26)
export const $ = (s, r = document) => r.querySelector(s);
export const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));

export const api = async (url, opts = {}) => {
  const r = await fetch(url, opts);
  const ct = r.headers.get('content-type') || '';
  if (ct.includes('json')) return r.json();
  return r.text();
};
export const post = (url, body) => api(url, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});

// 화면 표시용 숫자: 1,000 이상은 자리 구분 + 소수 한 자리까지 (CSV · LaTeX 내보내기는 원래 값)
export const fmt = (v, d = 2) => (v === null || v === undefined || v === '') ? '–'
  : (typeof v === 'number' ? (Math.abs(v) >= 1000 ? v.toLocaleString('en-US', {maximumFractionDigits: 1})
    : (Number.isInteger(v) ? String(v) : v.toFixed(d))) : v);
export const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
export const stamp = t => new Date(t * 1000).toLocaleString('ko-KR', {year: 'numeric', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit'});
export const deep = o => JSON.parse(JSON.stringify(o));
// 감소율 (비교 기준 대비, + = 줄어듦)
export const pct = (base, v) => (typeof base === 'number' && typeof v === 'number' && base > 0) ? (base - v) / base * 100 : null;
// 변화율 표시: − = 줄어듦(좋음)
export const sgnPct = v => v == null ? '–' : (v > 0 ? '−' : v < 0 ? '+' : '') + Math.abs(v).toFixed(1) + '%';
export const clsPct = v => v == null ? '' : (v > 0.05 ? 'good' : (v < -0.05 ? 'bad' : ''));

export function statusPill(s) {
  const up = String(s || '').toUpperCase();
  let cls = 'mute';
  if (up.includes('OPTIMAL')) cls = 'ok';
  else if (up.includes('FEASIBLE') || up.includes('TIME') || up.includes('HEURISTIC') || up.includes('ROLLING')) cls = 'warn';
  else if (up.includes('ERROR') || up.includes('INFEASIBLE') || up.includes('SKIP') || up.includes('CANCEL')) cls = 'err';
  return `<span class="pill ${cls}">${esc(s || '–')}</span>`;
}
export const typeChip = t => `<span class="typechip t-${esc(t)}">${esc(t)}</span>`;

export const TYPE_COLOR = {DS: 'var(--t-ds)', LD: 'var(--t-ld)', GI: 'var(--t-gi)', GO: 'var(--t-go)',
  RH: 'var(--t-rh)', AS: 'var(--t-assist)', BK: 'var(--t-bk)'};
export const CRANE_COLOR = {SC: 'var(--sc)', LC: 'var(--lc)'};
export const ROLE_LABEL = {baseline: '비교군', proposed: '제안', heuristic: '휴리스틱'};
export const OBJ_LABEL = {makespan: 'makespan 최소화', truck_wait: '모든 트럭 대기 합 최소화', go_wait: 'GO 트럭 대기 합 최소화'};
// 모델 묶음: 정적 (정보를 처음부터 다 앎) / 롤링 (정보가 들어오는 대로 다시 계획)
export const METHOD_GROUPS = [
  {key: 'static', title: 'ver2 MIP', note: '협업 (없음 · 있음) × 순서 규칙 (고정 · 이웃 1칸 · 유형 기준). 도착 정보를 처음부터 다 안다고 보고 한 번에 계획', test: m => !m.key.startsWith('rolling_')},
  {key: 'rolling', title: '롤링', note: 'AGV 는 H분 전, 외부트럭은 도착할 때 알고 새 정보마다 다시 계획', test: m => m.key.startsWith('rolling_')},
];

// 크레인을 쓸 수 없는 시간 BK: 결과 key(method) = 'coop@bk' · 'coop@main', base_method = 'coop', variant = 'bk' | 'main'
export const BK_LABEL = {bk: 'BK 포함', main: '본 작업만'};
export const BK_NOTE = {bk: '크레인을 쓸 수 없는 시간(모형 밖 AH · RH · BTB)을 실제 자리 · 실제 처리시간으로 넣은 시뮬레이션',
                        main: '같은 인스턴스에서 BK 를 뺀 시뮬레이션 (크레인 시작 위치 · 준비 시각은 같음)'};
export const M = r => (r && r.metrics) || {};
export const BASE = r => r.base_method || r.method;
export const VAR = r => r.variant || '';
export const LBL = r => VAR(r) ? String(r.label || '').replace(/ · (BK 포함|본 작업만)$/, '') : (r.label || r.method);
export function bkGroups(rs) {
  return [...new Set(rs.map(VAR))].map(v => ({v, label: BK_LABEL[v] || '', rs: rs.filter(r => VAR(r) === v)}));
}
export function bkInterleave(rs) {
  const order = [...new Set(rs.map(BASE))], vo = ['', 'bk', 'main'];
  return rs.slice().sort((a, b) => order.indexOf(BASE(a)) - order.indexOf(BASE(b)) || vo.indexOf(VAR(a)) - vo.indexOf(VAR(b)));
}

// 전역 상태
export const state = {
  config: null, instance: null, instanceSrc: '', selected: new Set(), objective: 'makespan',
  run: null,           // 지금 실행 (③ 단계): {id, results, logs, figures, snap, instance, console}
};
export function rkeyLabel(k) {
  const [b, v] = String(k || '').split('@');
  const m = ((state.config || {}).methods || []).find(x => x.key === b);
  return (m ? m.label : b) + (v ? ' · ' + (BK_LABEL[v] || v) : '');
}
export const methodInfo = key => ((state.config || {}).methods || []).find(m => m.key === key) || {};

// 간단한 알림 (화면끼리)
const subs = {};
export const on = (ev, fn) => (subs[ev] = subs[ev] || []).push(fn);
export const emit = (ev, data) => (subs[ev] || []).forEach(fn => fn(data));
export const go = hash => { if (location.hash !== hash) location.hash = hash; else emit('route'); };

export function copyText(txt) {
  if (navigator.clipboard && navigator.clipboard.writeText) return navigator.clipboard.writeText(txt).catch(() => fallbackCopy(txt));
  fallbackCopy(txt); return Promise.resolve();
}
function fallbackCopy(txt) {
  const ta = document.createElement('textarea'); ta.value = txt; ta.style.position = 'fixed'; ta.style.opacity = '0';
  document.body.appendChild(ta); ta.select(); try { document.execCommand('copy'); } catch (e) {} document.body.removeChild(ta);
}
export function download(name, text, type = 'text/plain') {
  const blob = new Blob([text], {type});
  const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
export const store = {
  get: (k, d = null) => { try { const v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch (e) { return d; } },
  set: (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} },
};
