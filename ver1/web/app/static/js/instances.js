// 인스턴스: 저장된 인스턴스 목록 · 열기
import {$, $$, api, post, esc, stamp, go, pct, sgnPct, clsPct} from './core.js';
import {setInstance, instFacts} from './instance.js';
import {previewSVG} from './charts.js';

const L = {list: null, q: ''};

export async function renderInstanceList(page) {
  page.innerHTML = `<div class="page-h"><div><h1>인스턴스</h1><div class="sub">저장한 인스턴스. 실험 세트를 목록에 저장하거나 실행할 때 '인스턴스 저장' 을 켜면 쌓입니다.</div></div>
      <div class="acts"><button class="btn" id="btn-reload">새로고침</button></div></div>
    <div class="listbar"><input type="search" id="q" placeholder="이름 · 메모 검색" value="${esc(L.q)}" aria-label="검색"><span class="muted small" id="cnt"></span></div>
    <div class="panel"><div class="panel-b tight" id="list"><div class="empty"><span class="spinner"></span></div></div></div>`;
  const draw = () => {
    const q = L.q.trim().toLowerCase();
    const list = (L.list || []).filter(i => !q || [i.name, i.id, i.note].some(v => String(v || '').toLowerCase().includes(q)));
    $('#cnt', page).textContent = `${list.length} / ${(L.list || []).length}개`;
    $('#list', page).innerHTML = list.length ? `<div class="tblwrap"><table class="tbl clickrows runs"><thead><tr><th>이름</th><th class="num">작업 (SC · LC)</th><th class="num">rehandle</th><th class="num">bay</th><th class="num">실행</th><th>만든 때</th><th></th></tr></thead>
      <tbody>${list.map(i => `<tr data-inst="${esc(i.id)}"><td><div class="t">${esc(i.name || i.id)}</div>${i.note ? `<div class="meta">${esc(i.note.slice(0, 140))}</div>` : ''}</td>
        <td class="num" data-k="작업">${i.num_jobs} <span class="muted">(${i.num_sc} · ${i.num_lc})</span></td><td class="num" data-k="rehandle">${i.num_rehandles}</td><td class="num" data-k="bay">${i.n_bay}</td>
        <td class="num" data-k="실행">${i.run_count ? i.run_count : '<span class="muted">0</span>'}</td><td class="small muted">${stamp(i.created_at)}</td>
        <td class="num act"><button class="btn sm d" data-del="${esc(i.id)}">삭제</button></td></tr>`).join('')}</tbody></table></div>`
      : `<div class="empty">${q ? '검색과 맞는 인스턴스가 없습니다.' : '저장된 인스턴스가 없습니다.'}</div>`;
    $$('[data-inst]', page).forEach(tr => tr.onclick = e => { if (e.target.dataset.del) return; go('#/instances/' + tr.dataset.inst); });
    $$('[data-del]', page).forEach(b => b.onclick = async e => {
      e.stopPropagation(); if (!confirm('이 인스턴스를 지울까요? 이 인스턴스로 돌린 실행 결과는 그대로 남습니다.')) return;
      await fetch('/api/instances/' + b.dataset.del, {method: 'DELETE'}); L.list = L.list.filter(x => x.id !== b.dataset.del); draw();
    });
  };
  const load = async () => { L.list = (await api('/api/instances')).instances || []; draw(); };
  $('#q', page).oninput = e => { L.q = e.target.value; draw(); };
  $('#btn-reload', page).onclick = load;
  if (L.list) draw();
  await load();
}

export async function renderInstanceDetail(page, id) {
  page.innerHTML = '<div class="empty"><span class="spinner"></span></div>';
  const [d, rr] = await Promise.all([api('/api/instances/' + id), api(`/api/instances/${id}/runs`)]);
  if (!d.instance) { page.innerHTML = `<a class="back" href="#/instances">← 인스턴스</a><div class="empty">이 인스턴스를 찾지 못했습니다.</div>`; return; }
  const inst = d.instance, runs = rr.runs || [], f = instFacts(inst), p = inst.params;
  const line = seq => seq.map(j => `<span class="tk${j.type === 'BK' ? ' rh' : ''}">${esc(j.id)} @${j.bay}${j.r_c ? ` · RH${j.r_c}` : ''}</span>`).join(' → ') || '<span class="muted">없음</span>';
  page.innerHTML = `<a class="back" href="#/instances">← 인스턴스</a>
    <div class="page-h"><div><h1 id="it">${esc(inst.name || inst.id)}</h1><div class="sub"><code>${esc(inst.id)}</code>${inst.note ? ' · ' + esc(inst.note) : ''}</div></div>
      <div class="acts"><button class="btn" id="b-ren">이름 바꾸기</button><button class="btn y" id="b-use">이 인스턴스로 실행</button></div></div>
    <div class="panel"><div class="panel-b"><div class="inst-head"><div>
      <div class="facts" style="margin-top:0">
        <div class="fact sc"><div class="k">SC 본 작업</div><div class="v">${f.sc} <small>DS ${f.ds} · LD ${f.ld}</small></div></div>
        <div class="fact lc"><div class="k">LC 본 작업</div><div class="v">${f.lc} <small>GI ${f.gi} · GO ${f.go}</small></div></div>
        <div class="fact"><div class="k">rehandle</div><div class="v">${f.rh} <small>적하 ${f.rhLd} · 반출 ${f.rhGo}</small></div></div>
        ${f.bk ? `<div class="fact bk"><div class="k">BK</div><div class="v">${f.bk}</div></div>` : ''}
        <div class="fact"><div class="k">야드</div><div class="v">${f.bays} <small>bay</small></div></div></div>
      <div class="kv" style="margin-top:10px"><span class="k">시간 파라미터</span><span>t̂ ${p.t_hat} · 집기/놓기 ${p.pick}/${p.drop} · ρ ${p.rh_inplace}${p.rh_handle != null ? ` · rehandle 집기 + 놓기 ${p.rh_handle}` : ''}${[p.pick_sc, p.drop_sc, p.pick_lc, p.drop_lc].some(x => x != null) ? ` · 크레인별 본 작업 집기/놓기 SC ${p.pick_sc ?? p.pick}/${p.drop_sc ?? p.drop} · LC ${p.pick_lc ?? p.pick}/${p.drop_lc ?? p.drop}` : ''} · 안전 여유 ${p.safety_margin} (안전거리 ${p.safety_margin + 1} bay)</span></div>
      <details class="fold" style="margin-top:14px"><summary>작업 순서</summary><div style="margin-top:8px">
        <div class="seqline"><b style="color:var(--sc)">SC</b> → ${line(inst.seq_sc)}</div><div class="seqline"><b style="color:var(--lc)">LC</b> → ${line(inst.seq_lc)}</div></div></details>
    </div><div class="preview">${previewSVG(inst)}</div></div></div></div>
    <div class="panel"><div class="panel-h"><h2>이 인스턴스로 돌린 실행</h2><span class="note">${runs.length}건</span></div>
      <div class="panel-b tight">${runs.length ? `<div class="tblwrap"><table class="tbl clickrows runs"><thead><tr><th>실험</th><th>모델별 Σ 트럭 대기 (비교군 대비)</th></tr></thead><tbody>
        ${runs.map(r => { const base = (r.summary || []).filter(s => (s.base_method || s.method) === 'baseline');
          return `<tr data-run="${esc(r.run_id)}"><td><div class="t">${esc(r.label || r.run_id)}</div><div class="meta">${stamp(r.created_at)}${r.owner ? ' · ' + esc(r.owner) : ''}</div></td>
          <td>${(r.summary || []).map(s => { const b = base.find(x => (x.variant || '') === (s.variant || '')); const dd = b && s !== b ? pct(b.truck_wait, s.truck_wait) : null;
            return `<span class="tag" style="margin:2px 4px 2px 0">${esc(s.label || s.method)} <b>${s.truck_wait == null ? '–' : Math.round(s.truck_wait).toLocaleString('en-US')}</b>${dd != null ? ` <span class="${clsPct(dd)}">${sgnPct(dd)}</span>` : ''}</span>`; }).join('')}</td></tr>`; }).join('')}
      </tbody></table></div>` : '<div class="empty">아직 이 인스턴스로 실행한 기록이 없습니다.</div>'}</div></div>`;
  $$('[data-run]', page).forEach(tr => tr.onclick = () => go('#/results/' + tr.dataset.run));
  $('#b-use', page).onclick = () => { setInstance(inst, '저장된 인스턴스'); go('#/run/1'); };
  $('#b-ren', page).onclick = async () => {
    const cur = inst.name || inst.id, next = prompt('인스턴스 이름', cur);
    if (next === null || !next.trim() || next === cur) return;
    const res = await post(`/api/instances/${id}/rename`, {name: next.trim()});
    if (res.error) { alert(res.error); return; }
    inst.name = res.name; $('#it', page).textContent = res.name; L.list = null;
  };
}
