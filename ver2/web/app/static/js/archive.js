// 결과 보관함: 목록 · 열기 (결과 화면은 resultview 와 같음)
import {$, $$, api, post, esc, fmt, stamp, pct, sgnPct, clsPct, state, go, OBJ_LABEL, BK_LABEL} from './core.js';
import {mountResults, resetResultUI} from './resultview.js';
import {setInstance} from './instance.js';

const L = {runs: null, q: ''};

// 실행 하나의 요약: 모드별 '가장 많이 줄인 모델' (비교군 대비 트럭 대기)
function bestOf(summary) {
  const vs = [...new Set((summary || []).map(s => s.variant || ''))];
  return vs.map(v => {
    const ss = (summary || []).filter(s => (s.variant || '') === v);
    const base = ss.find(s => (s.base_method || s.method) === 'baseline' && s.truck_wait != null);
    const cands = ss.filter(s => !['baseline', 'rolling_baseline'].includes(s.base_method || s.method) && s.truck_wait != null);
    if (!base || !cands.length) return {v, base, best: null};
    const best = cands.reduce((a, b) => (b.truck_wait < a.truck_wait ? b : a));
    return {v, base, best, d: pct(base.truck_wait, best.truck_wait)};
  });
}
const short = s => String(s.label || s.method).replace(/ · (BK 포함|본 작업만)$/, '');

export async function renderResultsList(page) {
  page.innerHTML = `<div class="page-h"><div><h1>결과</h1><div class="sub">저장된 실행 결과. 행을 누르면 핵심 숫자 · 비교표 · Gantt 를 봅니다.</div></div>
      <div class="acts"><a class="btn" href="/api/runs.csv">전체 CSV</a><button class="btn" id="btn-reload">새로고침</button></div></div>
    <div class="listbar"><input type="search" id="q" placeholder="실험 이름 · 실행자 · 인스턴스 검색" value="${esc(L.q)}" aria-label="검색"><span class="muted small" id="cnt"></span></div>
    <div class="panel"><div class="panel-b tight" id="list"><div class="empty"><span class="spinner"></span></div></div></div>`;
  const draw = () => {
    const q = L.q.trim().toLowerCase();
    const runs = (L.runs || []).filter(r => !q || [r.label, r.owner, r.instance_name, r.run_id].some(v => String(v || '').toLowerCase().includes(q)));
    $('#cnt', page).textContent = `${runs.length} / ${(L.runs || []).length}개`;
    $('#list', page).innerHTML = runs.length ? `<div class="tblwrap"><table class="tbl clickrows runs"><thead><tr><th>실험</th><th>인스턴스</th><th>가장 많이 줄인 모델 (비교군 대비 Σ 트럭 대기)</th><th class="num">모델</th><th></th></tr></thead>
      <tbody>${runs.map(r => {
        const bs = bestOf(r.summary), nm = (r.summary || []).length, nErr = (r.summary || []).filter(s => /ERROR|SKIP/.test(String(s.status))).length;
        return `<tr data-run="${esc(r.run_id)}"><td><div class="t">${esc(r.label || r.run_id)}</div>
            <div class="meta">${stamp(r.created_at)}${r.owner ? ` · ${esc(r.owner)}` : ''} · ${esc(OBJ_LABEL[r.objective] || r.objective || '')}</div></td>
          <td><div>${esc(r.instance_name || r.instance_id || '')}</div><div class="meta">${r.num_jobs}작업 · RH ${r.num_rehandles}</div></td>
          <td>${bs.map(b => b.best ? `<div class="mb" style="grid-template-columns:${bs.length > 1 ? '64px ' : ''}minmax(0,1fr) 70px">${bs.length > 1 ? `<span class="muted">${esc(BK_LABEL[b.v] || '')}</span>` : ''}
              <span class="nm">${esc(short(b.best))}</span><span class="pv ${clsPct(b.d)}">${sgnPct(b.d)}</span></div>`
            : `<div class="mb"><span class="nm muted">${b.base ? '비교군만 돌림' : '비교군 없음'}</span><span></span></div>`).join('')}</td>
          <td class="num" data-k="모델">${nm}${nErr ? ` <span class="pill err">${nErr}</span>` : ''}</td>
          <td class="num act"><button class="btn sm d" data-del="${esc(r.run_id)}" aria-label="삭제">삭제</button></td></tr>`;
      }).join('')}</tbody></table></div>`
      : `<div class="empty">${q ? '검색과 맞는 결과가 없습니다.' : "저장된 결과가 없습니다.<br>실행할 때 '결과 저장' 을 켜면 여기에 쌓입니다."}</div>`;
    $$('[data-run]', page).forEach(tr => tr.onclick = e => { if (e.target.dataset.del) return; go('#/results/' + tr.dataset.run); });
    $$('[data-del]', page).forEach(b => b.onclick = async e => {
      e.stopPropagation(); if (!confirm('이 실행 결과를 지울까요? 되돌릴 수 없습니다.')) return;
      await fetch('/api/runs/' + b.dataset.del, {method: 'DELETE'}); L.runs = L.runs.filter(x => x.run_id !== b.dataset.del); draw();
    });
  };
  const load = async () => { L.runs = (await api('/api/runs')).runs || []; draw(); };
  $('#q', page).oninput = e => { L.q = e.target.value; draw(); };
  $('#btn-reload', page).onclick = load;
  if (L.runs) draw();
  await load();
}

export async function renderRunDetail(page, runId) {
  page.innerHTML = '<div class="empty"><span class="spinner"></span></div>';
  const d = await api('/api/runs/' + runId);
  if (!d.run) { page.innerHTML = `<a class="back" href="#/results">← 결과</a><div class="empty">이 실행을 찾지 못했습니다.</div>`; return; }
  const run = d.run, rs = run.results || [];
  resetResultUI();
  page.innerHTML = `<a class="back" href="#/results">← 결과</a>
    <div class="page-h"><div><h1 id="rt">${esc(run.label || runId)}</h1>
      <div class="rv-meta"><span>${stamp(run.created_at)}</span>${run.owner ? `<span>실행자 <b>${esc(run.owner)}</b></span>` : ''}
        <span>인스턴스 <b>${esc(run.instance_name || run.instance_id || '')}</b></span><span>${run.num_jobs}작업 · RH ${run.num_rehandles}</span>
        ${run.bk_mode ? `<span>BK ${esc({both: '포함 · 본 작업만 둘 다', bk: '포함', main: '빼고 본 작업만'}[run.bk_mode] || run.bk_mode)}</span>` : ''}
        ${run.cancelled ? '<span class="pill warn">취소된 실행</span>' : ''}<span><code>${esc(runId)}</code></span></div></div>
      <div class="acts"><button class="btn" id="b-ren">이름 바꾸기</button><a class="btn" href="/api/runs/${esc(runId)}/schedule.csv">스케줄 CSV</a>
        <button class="btn y" id="b-inst">이 인스턴스로 다시 실행</button></div></div>
    <div id="res"></div>`;
  const {figures} = await api(`/api/runs/${runId}/figures`);
  mountResults($('#res', page), {instance: run.instance, results: rs, logs: {}, figures: {}, figureCounts: figures, runId,
    actual: ((run.instance || {}).meta || {}).actual, objectiveLabel: '목적함수: ' + (OBJ_LABEL[run.objective] || run.objective || '')});
  $('#b-inst', page).onclick = () => { setInstance(run.instance, `결과 '${run.label}' 의 인스턴스`); go('#/run/1'); };
  $('#b-ren', page).onclick = async () => {
    const cur = run.label || runId, next = prompt('실험 이름', cur);
    if (next === null || !next.trim() || next === cur) return;
    const res = await post(`/api/runs/${runId}/rename`, {label: next.trim()});
    if (res.error) { alert(res.error); return; }
    run.label = res.label; $('#rt', page).textContent = res.label; L.runs = null;
  };
}
