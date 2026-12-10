// 시작 · 주소(#/…) 따라 화면 고르기 · 옆 메뉴의 서버 상태 · 화면 업데이트 알림
import {$, $$, api, esc, state, on, store, deep, rkeyLabel} from './core.js';
import {renderInstanceStep, validateSoon, setInstance} from './instance.js';
import {renderModelStep} from './models.js';
import {renderRunStep, stepperHTML, bindStepper} from './run.js';
import {renderResultsList, renderRunDetail} from './archive.js';
import {renderPaper} from './paper.js';
import {renderInstanceList, renderInstanceDetail} from './instances.js';

const page = () => $('#page');
let route = {};

function parse() {
  const parts = (location.hash || '').replace(/^#\/?/, '').split('/').filter(Boolean);
  const [a, b] = parts;
  if (a === 'results') return {nav: 'results', id: b ? decodeURIComponent(b) : null};
  if (a === 'table') return {nav: 'table'};
  if (a === 'instances') return {nav: 'instances', id: b ? decodeURIComponent(b) : null};
  return {nav: 'run', step: Math.min(3, Math.max(1, +b || 1))};
}
async function render() {
  route = parse();
  $$('[data-nav]').forEach(a => { const on_ = a.dataset.nav === route.nav; a.classList.toggle('on', on_); a.setAttribute('aria-current', on_ ? 'page' : 'false'); });
  const p = page();
  window.scrollTo(0, 0);
  try {
    if (route.nav === 'run') {
      document.title = ['인스턴스', '모델', '결과'][route.step - 1] + ' · Rehandle 협업 스케줄링';
      p.innerHTML = `<div id="stepper-host"></div><div id="step-host"></div>`;
      drawStepper();
      const host = $('#step-host');
      if (route.step === 1) renderInstanceStep(host);
      else if (route.step === 2) renderModelStep(host);
      else renderRunStep(host);
    } else if (route.nav === 'results') {
      document.title = '결과 · Rehandle 협업 스케줄링';
      route.id ? await renderRunDetail(p, route.id) : await renderResultsList(p);
    } else if (route.nav === 'table') {
      document.title = '논문 표 · Rehandle 협업 스케줄링';
      await renderPaper(p);
    } else if (route.nav === 'instances') {
      document.title = '인스턴스 · Rehandle 협업 스케줄링';
      route.id ? await renderInstanceDetail(p, route.id) : await renderInstanceList(p);
    }
  } catch (e) {
    console.error(e);
    p.insertAdjacentHTML('beforeend', `<div class="msg err">화면을 그리다 오류가 났습니다: ${esc(e.message)}. 새로고침해 보세요.</div>`);
  }
}
function drawStepper() {
  const h = $('#stepper-host'); if (!h || route.nav !== 'run') return;
  h.innerHTML = stepperHTML(route.step); bindStepper(h);
}
on('validated', drawStepper);
on('run-tick', drawStepper);
on('run', () => { drawStepper(); sideJobs(); });
on('route', render);
window.addEventListener('hashchange', render);

// ---------------------------------------------------------------- 옆 메뉴: 서버 상태
async function sideJobs() {
  let jobs = [];
  try { jobs = ((await api('/api/jobs')).jobs || []).filter(j => j.status === 'running' || j.status === 'queued'); } catch (e) { return; }
  const run = jobs.filter(j => j.status === 'running'), q = jobs.filter(j => j.status === 'queued');
  $('#side-jobs').innerHTML = !jobs.length ? '<span class="dot"></span>쉬는 중'
    : run.map(j => `<div class="job"><span class="dot busy"></span>${esc(j.label || j.run_id)}<br><span class="who">${esc(j.owner || '익명')} · ${j.progress}/${j.total}${j.current ? ' · ' + esc(rkeyLabel(j.current)) : ''}</span></div>`).join('')
      + (q.length ? `<div class="who" style="margin-top:4px">대기 ${q.length}건</div>` : '');
}
setInterval(() => { if (!document.hidden) sideJobs(); }, 8000);

// ---------------------------------------------------------------- 화면 · 서버 코드가 바뀌면 알림
const VERSION = {ui: null};
async function checkVersion() {
  let v; try { v = await api('/api/version'); } catch (e) { return; }
  if (VERSION.ui === null) VERSION.ui = v.ui;
  const msgs = [];
  if (v.ui !== VERSION.ui) msgs.push('화면 파일이 업데이트됐습니다. 새로고침하면 새 화면이 열립니다.');
  if ((v.stale_py || []).length) msgs.push(`서버가 켜진 뒤 바뀐 코드가 있어 서버를 다시 켜야 합니다 (${v.stale_py.slice(0, 3).join(', ')}${v.stale_py.length > 3 ? ' …' : ''}).`);
  $('#banner-msg').textContent = msgs.join(' ');
  $('#banner-reload').hidden = v.ui === VERSION.ui;
  $('#banner').classList.toggle('show', msgs.length > 0);
}
$('#banner-reload').onclick = () => location.reload();
setInterval(checkVersion, 15000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) { checkVersion(); sideJobs(); } });

// ---------------------------------------------------------------- 시작
(async function boot() {
  state.config = await api('/api/config');
  VERSION.ui = (state.config.version || {}).ui ?? null;
  const ms = state.config.methods, okKeys = ms.filter(m => m.available).map(m => m.key);
  const sel = store.get('rw_sel', null);
  state.selected = new Set(Array.isArray(sel) ? sel.filter(k => okKeys.includes(k)) : okKeys.filter(k => ['baseline', 'rule_ls', 'rolling_nohelp', 'rolling_rule_ls'].includes(k)));
  state.instance = deep(state.config.default_instance); state.instanceSrc = '예제';
  validateSoon();
  const on_ = okKeys.length;
  $('#side-models').innerHTML = `<span class="dot${on_ === ms.length ? '' : ' off'}"></span>${on_} / ${ms.length}개 쓸 수 있음`;
  $('#side-models').title = state.config.notebook_dir || '';
  if (!location.hash) history.replaceState(null, '', '#/run/1');
  render(); sideJobs(); checkVersion();
})();
export {setInstance};
