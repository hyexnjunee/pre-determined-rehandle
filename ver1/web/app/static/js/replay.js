// 결과 화면의 그림: 같이 재생(시간–bay 궤적) · 대기 분해 막대 · 지표별 비교표
import {$, $$, esc, fmt, statusPill, M, BASE, VAR, LBL, bkGroups, TYPE_COLOR} from './core.js';

const IS_BASE = k => k === 'baseline' || k === 'rolling_baseline';
const LINE = {SC: 'var(--sc)', LC: 'var(--lc)', AS: 'var(--t-assist)', BK: '#8f99a6'};
const SPEEDS = {slow: ['느리게', 45], normal: ['보통', 20], fast: ['빠르게', 8]};   // 전체를 몇 초에 재생
const RP = {pick: null, t: null, playing: false, speed: 'normal', raf: 0};

// ---------------------------------------------------------------- 궤적 다시 그리기 (스케줄 → 시각별 bay)
// 스케줄의 start 는 o 에서 집기 시작하는 시각. 빈 이동은 '가장 늦게 출발' 로 본다.
function tracks(r, inst) {
  const p = (inst && inst.params) || {}, th = +p.t_hat || 1, drop0 = +p.drop || 0;
  // 본 작업은 원래 크레인의 놓기 시간 (크레인별 값이 있으면), rehandle · BK 는 공통 값
  const dropOf = e => e.kind === 'main' ? (+(p[(e.home || e.crane) === 'SC' ? 'drop_sc' : 'drop_lc'] ?? p.drop) || 0) : drop0;
  const blk = (inst && inst.block) || {}, out = {};
  ['SC', 'LC'].forEach(c => {
    const es = (r.schedule || []).filter(e => e.crane === c).sort((a, b) => a.start - b.start);
    const key = c === 'SC' ? 'sc_init' : 'lc_init';
    let pos = blk[key] ?? (inst || {})[key] ?? (es[0] ? es[0].o : 0), t = 0;
    const pts = [[0, pos]], segs = [];
    es.forEach(e => {
      const leave = Math.max(t, e.start - Math.abs(e.o - pos) * th);
      pts.push([leave, pos], [e.start, e.o]);
      const drop = dropOf(e), tv = Math.abs(e.d - e.o) * th, t1 = Math.max(e.start, e.end - drop - tv), t2 = Math.max(t1, e.end - drop);
      const sp = [[e.start, e.o], [t1, e.o], [t2, e.d], [e.end, e.d]];
      segs.push({e, pts: sp}); pts.push(sp[1], sp[2], sp[3]);
      t = e.end; pos = e.d;
    });
    out[c] = {pts, segs, es};
  });
  return out;
}
function posAt(pts, t) {
  if (!pts.length) return null;
  if (t <= pts[0][0]) return pts[0][1];
  for (let i = 1; i < pts.length; i++) {
    if (t <= pts[i][0]) { const [t0, y0] = pts[i - 1], [t1, y1] = pts[i]; return t1 > t0 ? y0 + (y1 - y0) * (t - t0) / (t1 - t0) : y1; }
  }
  return pts[pts.length - 1][1];
}
const nice = (span, n) => { const raw = span / n, mag = Math.pow(10, Math.floor(Math.log10(Math.max(raw, 1e-9)))), k = raw / mag; return (k <= 1 ? 1 : k <= 2 ? 2 : k <= 5 ? 5 : 10) * mag; };
const taskName = e => e.kind === 'BK' ? `${e.task} (크레인을 쓸 수 없는 시간)` : e.kind === 'RH' ? `${e.task} rehandle${e.assisted ? ' · 반대편 지원' : ''}` : `${e.task} (${e.job_type})`;

// 한 모델의 그림 자료
function model(r, inst, T) {
  const tr = tracks(r, inst), mains = (r.schedule || []).filter(e => e.kind === 'main');
  const nb = ((inst || {}).block || {}).n_bay || Math.max(1, ...(r.schedule || []).map(e => Math.max(e.o, e.d))) - 1;
  const ev = []; mains.forEach(e => { ev.push([e.ready, 1]); ev.push([e.truck_out, -1]); });
  ev.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  const q = [[0, 0]]; let n = 0; ev.forEach(([t, d]) => { n += d; q.push([t, n]); });
  return {r, tr, mains, nb, q, qmax: Math.max(1, ...q.map(x => x[1])), T};
}
const G = {W: 390, padL: 32, padR: 10, top: 16, H: 220, gap: 22, qH: 40, bot: 20};
function panelSVG(m, i) {
  const {W, padL, padR, top, H, gap, qH, bot} = G, iw = W - padL - padR, T = m.T, ymax = m.nb + 1;
  const X = t => padL + iw * t / T, Y = b => top + H - H * b / ymax, qy0 = top + H + gap + qH, QY = v => qy0 - qH * v / m.qmax;
  const ts = nice(T, 5), bs = nice(ymax, 5);
  let g = '';
  for (let t = 0; t <= T + 1e-6; t += ts) g += `<line x1="${X(t)}" y1="${top}" x2="${X(t)}" y2="${qy0}" stroke="#e7ebef"/><text x="${X(t)}" y="${qy0 + 14}" text-anchor="middle" class="ax">${(t / 60).toFixed(0)}</text>`;
  for (let b = 0; b <= ymax; b += bs) g += `<line x1="${padL}" y1="${Y(b)}" x2="${W - padR}" y2="${Y(b)}" stroke="#eef1f4"/><text x="${padL - 6}" y="${Y(b) + 3.5}" text-anchor="end" class="ax">${b}</text>`;
  g += `<text x="${padL}" y="${top - 5}" class="ax">bay · 위가 육측 TP</text><text x="${W - padR}" y="${qy0 + 14}" text-anchor="end" class="ax">분</text>`;
  const path = pts => pts.map(([t, b], k) => `${k ? 'L' : 'M'}${X(t).toFixed(1)},${Y(b).toFixed(1)}`).join('');
  let ghost = '', live = '';
  ['SC', 'LC'].forEach(c => {
    const k = m.tr[c]; if (!k.pts.length) return;
    const thin = `<path d="${path(k.pts)}" fill="none" stroke="${LINE[c]}" stroke-width="1" stroke-dasharray="3 3"/>`;
    const thick = k.segs.map(s => { const e = s.e, col = e.kind === 'BK' ? LINE.BK : (e.kind === 'RH' && e.assisted ? LINE.AS : LINE[c]);
      return `<path d="${path(s.pts)}" fill="none" stroke="${col}" stroke-width="${e.kind === 'main' ? 2.6 : 2}" stroke-linecap="round"${e.kind === 'RH' && !e.assisted ? ' stroke-opacity=".5"' : ''}><title>${esc(c)} · ${esc(taskName(e))} · ${fmt(e.start)} → ${fmt(e.end)} s · bay ${e.o} → ${e.d}</title></path>`; }).join('');
    ghost += thin + thick; live += thin + thick;
  });
  const rep = (M(m.r).replan_times || []).map(t => `<path d="M${X(t) - 3.5},${top - 1}h7l-3.5,6z" fill="#7c3aed"><title>작업 투입 · 재계획 ${fmt(t)} s</title></path>`).join('');
  const qpath = m.q.map(([t, v], k) => `${k ? `H${X(t).toFixed(1)}V` : `M${X(t).toFixed(1)},`}${QY(v).toFixed(1)}`).join('') + `H${X(T)}`;
  return `<svg viewBox="0 0 ${W} ${qy0 + bot}" class="rp-svg" data-rp="${i}" role="img" aria-label="${esc(m.r.label)} 시간–bay 궤적">
    <defs><clipPath id="rpc${i}"><rect x="${padL}" y="0" width="${iw}" height="${qy0 + bot}" data-clip></rect></clipPath></defs>
    ${g}<g opacity=".22">${ghost}</g><g clip-path="url(#rpc${i})">${live}
      <path d="${qpath}V${qy0}H${padL}Z" fill="#dfe6ee" stroke="none"/><path d="${qpath}" fill="none" stroke="var(--ink-3)" stroke-width="1.5"/></g>
    <line x1="${padL}" y1="${qy0}" x2="${W - padR}" y2="${qy0}" stroke="#c2cad4"/>
    <text x="${padL}" y="${top + H + gap - 6}" class="ax">기다리는 트럭 수 (최대 ${m.qmax})</text>
    ${rep}
    <line data-cur x1="${padL}" x2="${padL}" y1="${top}" y2="${qy0}" stroke="var(--ink)" stroke-width="1.2"/>
    <circle data-dot="SC" r="5" fill="${LINE.SC}" stroke="#fff" stroke-width="2"/><circle data-dot="LC" r="5" fill="${LINE.LC}" stroke="#fff" stroke-width="2"/></svg>`;
}

function defaultPick(rs) {
  const ok = rs.filter(r => (r.schedule || []).length && r.makespan != null);
  const g = bkGroups(ok)[0]; if (!g) return [];
  const base = g.rs.filter(r => IS_BASE(BASE(r))).slice(0, 1);
  const rest = g.rs.filter(r => !base.includes(r)).sort((a, b) => (M(a).truck_wait_sum ?? 1e18) - (M(b).truck_wait_sum ?? 1e18));
  return base.concat(rest).slice(0, 3).map(r => r.method);
}
export function replayHTML(rs) {
  const ok = rs.filter(r => (r.schedule || []).length && r.makespan != null);
  if (!ok.length) return '<div class="empty">재생할 스케줄이 없습니다.</div>';
  if (!RP.pick || !RP.pick.some(k => ok.some(r => r.method === k))) RP.pick = defaultPick(rs);
  const sel = ok.filter(r => RP.pick.includes(r.method));
  return `<div class="sect-h">같은 인스턴스, 같은 시계 <span class="note">고른 모델을 한 시간 축으로 같이 재생합니다. 굵은 선 = 작업 중, 점선 = 빈 이동 · 대기</span></div>
    <div class="chips" style="margin-bottom:12px">${ok.map(r => `<button class="chip${RP.pick.includes(r.method) ? ' on' : ''}" data-rpk="${esc(r.method)}" aria-pressed="${RP.pick.includes(r.method)}">${esc(r.label)}</button>`).join('')}</div>
    <div class="rp-bar"><button class="btn y" data-rp-play style="min-width:74px">재생</button><button class="btn" data-rp-reset>처음부터</button>
      <label class="rp-sp">속도 <select data-rp-speed>${Object.entries(SPEEDS).map(([k, [t]]) => `<option value="${k}"${RP.speed === k ? ' selected' : ''}>${t}</option>`).join('')}</select></label>
      <input type="range" data-rp-t min="0" max="1000" step="1" aria-label="재생 시각"><span class="rp-now" data-rp-now></span></div>
    <div class="rp-grid">${sel.map((r, i) => `<div class="rp-panel"><div class="rp-h"><b>${esc(LBL(r))}</b>${VAR(r) ? `<span class="tag">${esc(bkGroups([r])[0].label)}</span>` : ''}</div>
      <div class="rp-kpi"><div><span data-k="done">0</span><small>끝낸 본 작업</small></div><div><span data-k="q">0</span><small>기다리는 트럭</small></div><div><span data-k="w">0</span><small>누적 트럭 대기 (s)</small></div></div>
      <div data-rp-host="${i}"></div><div class="rp-doing" data-rp-doing></div></div>`).join('')}</div>
    <div class="legend rp-legend"><span><i style="background:${LINE.SC}"></i>SC</span><span><i style="background:${LINE.LC}"></i>LC</span>
      <span><i style="background:${LINE.AS}"></i>반대편 크레인이 대신한 rehandle</span><span><i style="background:${LINE.BK}"></i>BK 크레인을 쓸 수 없는 시간</span>
      <span>옅은 선 = 자기 rehandle</span><span><i style="background:#7c3aed;clip-path:polygon(0 0,100% 0,50% 100%)"></i>롤링 작업 투입 시점</span></div>
    <div class="hint">궤적은 저장된 스케줄(시작 · 끝 · 출발 bay · 도착 bay)에서 다시 그린 것입니다. 빈 이동은 가장 늦게 출발한 것으로 그려서, 크레인이 실제로 언제 움직이기 시작했는지는 다를 수 있습니다.</div>`;
}
export function bindReplay(host, rs, inst, again) {
  cancelAnimationFrame(RP.raf);
  const ok = rs.filter(r => (r.schedule || []).length && r.makespan != null), sel = ok.filter(r => (RP.pick || []).includes(r.method));
  $$('[data-rpk]', host).forEach(b => b.onclick = () => { const k = b.dataset.rpk, i = RP.pick.indexOf(k);
    if (i >= 0) { if (RP.pick.length > 1) RP.pick.splice(i, 1); } else { RP.pick.push(k); if (RP.pick.length > 4) RP.pick.shift(); }
    again(); });
  if (!sel.length || !$('[data-rp-t]', host)) return;
  const T = Math.max(1, ...sel.map(r => Math.max(...r.schedule.map(e => e.end))));
  const ms = sel.map(r => model(r, inst, T));
  ms.forEach((m, i) => { $(`[data-rp-host="${i}"]`, host).innerHTML = panelSVG(m, i); });
  if (RP.t == null || RP.t > T) RP.t = T;
  const panels = $$('.rp-panel', host), slider = $('[data-rp-t]', host), now = $('[data-rp-now]', host), playBtn = $('[data-rp-play]', host);
  const {W, padL, padR, top, H} = G, iw = W - padL - padR;
  const draw = () => {
    const t = RP.t, x = padL + iw * t / T;
    slider.value = Math.round(1000 * t / T); now.textContent = `t = ${fmt(Math.round(t))} s (${(t / 60).toFixed(1)}분)`;
    playBtn.textContent = RP.playing ? '멈춤' : '재생';
    ms.forEach((m, i) => {
      const p = panels[i], svg = $('svg', p), ymax = m.nb + 1;
      $('[data-clip]', svg).setAttribute('width', Math.max(0, x - padL));
      const cur = $('[data-cur]', svg); cur.setAttribute('x1', x); cur.setAttribute('x2', x);
      const doing = [];
      ['SC', 'LC'].forEach(c => { const k = m.tr[c], dot = $(`[data-dot="${c}"]`, svg), b = posAt(k.pts, t);
        if (b == null) { dot.setAttribute('visibility', 'hidden'); return; }
        dot.setAttribute('cx', x); dot.setAttribute('cy', top + H - H * b / ymax);
        const e = k.es.find(e => e.start <= t && t < e.end);
        doing.push(`<span><b style="color:${LINE[c]}">${c}</b> bay ${Math.round(b)} · ${e ? esc(taskName(e)) : (t >= (k.es.length ? k.es[k.es.length - 1].end : 0) ? '끝' : '이동 · 대기')}</span>`); });
      let done = 0, q = 0, w = 0;
      m.mains.forEach(e => { if (e.end <= t) done++; if (e.ready <= t) { w += Math.min(t, e.truck_out) - e.ready; if (t < e.truck_out) q++; } });
      $('[data-k="done"]', p).textContent = `${done} / ${m.mains.length}`; $('[data-k="q"]', p).textContent = q; $('[data-k="w"]', p).textContent = fmt(Math.round(w));
      $('[data-rp-doing]', p).innerHTML = doing.join('');
    });
  };
  let last = 0;
  const frame = ts => {
    if (!document.body.contains(slider)) { RP.playing = false; return; }
    if (RP.playing) { if (last) RP.t = Math.min(T, RP.t + (ts - last) / 1000 * T / SPEEDS[RP.speed][1]); last = ts;
      if (RP.t >= T) RP.playing = false; draw(); if (RP.playing) RP.raf = requestAnimationFrame(frame); }
  };
  const play = on => { RP.playing = on; last = 0; if (on) { if (RP.t >= T) RP.t = 0; RP.raf = requestAnimationFrame(frame); } draw(); };
  playBtn.onclick = () => play(!RP.playing);
  $('[data-rp-reset]', host).onclick = () => { RP.t = 0; play(false); };
  $('[data-rp-speed]', host).onchange = e => { RP.speed = e.target.value; };
  slider.oninput = () => { RP.playing = false; RP.t = T * slider.value / 1000; draw(); };
  draw(); if (RP.playing) { last = 0; RP.raf = requestAnimationFrame(frame); }
}

// ---------------------------------------------------------------- Σ 트럭 대기 분해 (작업 종류별 누적 막대)
const WTYPES = [['DS', '양하 (DS)'], ['LD', '적하 (LD)'], ['GI', '반입 (GI)'], ['GO', '반출 (GO)']];
export function waitBarsHTML(rs) {
  const ok = rs.filter(r => r.makespan != null && M(r).truck_wait_by_type);
  if (!ok.length) return '';
  const tot = r => WTYPES.reduce((a, [k]) => a + ((M(r).truck_wait_by_type[k] || {}).sum || 0), 0);
  const max = Math.max(1, ...ok.map(tot)), used = WTYPES.filter(([k]) => ok.some(r => (M(r).truck_wait_by_type[k] || {}).sum > 0));
  if (!used.length) return '';
  const rows = ok.map(r => { const by = M(r).truck_wait_by_type, t = tot(r);
    return `<div class="wb-row"><div class="wb-name">${esc(LBL(r))}</div><div class="wb-track">${used.map(([k, name]) => { const v = by[k] || {}; if (!v.sum) return '';
      const w = 100 * v.sum / max; return `<i style="width:${w.toFixed(2)}%;background:${TYPE_COLOR[k]}" title="${esc(name)} · 트럭 ${v.n}대 · 합 ${fmt(v.sum)} s · 평균 ${fmt(v.avg)} s">${w > 9 ? `<em>${(100 * v.sum / t).toFixed(0)}%</em>` : ''}</i>`; }).join('')}</div>
      <div class="wb-val">${fmt(t)}</div></div>`; }).join('');
  return `<div class="wb">${rows}</div><div class="legend" style="margin-top:8px">${used.map(([k, name]) => `<span><i style="background:${TYPE_COLOR[k]}"></i>${name}</span>`).join('')}<span>막대 길이 = Σ 트럭 대기 (s) · 칸 안 숫자 = 그 모델 안에서의 비중</span></div>`;
}

// ---------------------------------------------------------------- 지표별 비교 (행 = 지표, 열 = 모델, 행마다 가장 좋은 값 강조)
const num = v => typeof v === 'number' ? v : null;
const per = (k, c) => r => num((M(r)[k] || {})[c]);
const MROWS = [
  ['트럭 대기 (s)', [
    ['Σ 트럭 대기', r => num(M(r).truck_wait_sum), a => a.truck_wait_sum, true],
    ['트럭 한 대 평균', r => num(M(r).truck_wait_avg), null, true],
    ['가장 오래 기다린 트럭', r => num(M(r).truck_wait_max), null, true],
    ['AGV (DS · LD)', r => num(M(r).truck_wait_internal), a => a.truck_wait_internal, true],
    ['외부트럭 (GI · GO)', r => num(M(r).truck_wait_external), a => a.truck_wait_external, true],
    ['GO 만', r => num(M(r).go_wait_sum), a => a.go_wait_sum, true]]],
  ['완료 시각 (s)', [
    ['makespan', r => num(r.makespan), a => a.makespan, true],
    ['SC 마지막 작업 끝', per('finish_per_crane', 'SC'), null, true],
    ['LC 마지막 작업 끝', per('finish_per_crane', 'LC'), null, true]]],
  ['크레인 시간 (s)', [
    ['SC 작업 시간', per('busy_time_per_crane', 'SC')], ['LC 작업 시간', per('busy_time_per_crane', 'LC')],
    ['SC 쉬는 시간', per('idle_time_per_crane', 'SC')], ['LC 쉬는 시간', per('idle_time_per_crane', 'LC')]]],
  ['협업', [
    ['반대편이 대신한 rehandle', r => M(r).n_rehandles != null ? `${M(r).n_assisted || 0} / ${M(r).n_rehandles}` : null],
    ['지원 중 원래 크레인이 다른 일을 한 시간 (s)', r => M(r).n_assisted ? num(M(r).assist_overlap) : null],
    ['지원이 끝나기를 기다린 시간 (s)', r => M(r).n_assisted ? num(M(r).assist_home_wait) : null]]],
  ['풀이', [
    ['상태', r => ({html: statusPill(r.status)})],
    ['풀이 시간 (s)', r => num(r.solve_time)],
    ['gap', r => r.mip_gap == null ? null : (r.mip_gap * 100).toFixed(2) + '%']]],
];
export function metricTableHTML(rs, act) {
  const hasAct = !!(act && act.truck_wait_sum != null);
  if (!rs.length) return '';
  const cols = rs, ncol = cols.length + 1 + (hasAct ? 1 : 0);
  const body = MROWS.map(([title, rows]) => {
    const trs = rows.map(([name, get, getAct, lower]) => {
      const vals = cols.map(r => r.makespan == null && name !== '상태' ? null : get(r));
      if (vals.every(v => v == null) && !(hasAct && getAct)) return '';
      const nums = vals.filter(v => typeof v === 'number');
      const best = lower && nums.length > 1 && Math.min(...nums) < Math.max(...nums) ? Math.min(...nums) : null;
      return `<tr><td class="name">${esc(name)}</td>${vals.map(v => v == null ? '<td class="num muted">–</td>'
        : `<td class="num${v === best ? ' best' : ''}">${v && v.html ? v.html : (typeof v === 'number' ? fmt(v) : esc(v))}</td>`).join('')}
        ${hasAct ? `<td class="num act">${getAct && getAct(act) != null ? fmt(getAct(act)) : ''}</td>` : ''}</tr>`; }).join('');
    return trs ? `<tr class="grp"><td colspan="${ncol}">${esc(title)}</td></tr>${trs}` : '';
  }).join('');
  return `<div class="tblwrap"><table class="tbl mt"><thead><tr><th>지표</th>${cols.map(r => `<th class="num">${esc(LBL(r))}</th>`).join('')}${hasAct ? '<th class="num">실제 기록</th>' : ''}</tr></thead><tbody>${body}</tbody></table></div>
    <div class="hint">초록 굵은 값 = 그 행에서 가장 작은 값 (작을수록 좋은 지표만 표시).${hasAct ? ' 실제 기록에는 모형에 없는 작업도 섞여 있어 참고용입니다.' : ''}</div>`;
}
