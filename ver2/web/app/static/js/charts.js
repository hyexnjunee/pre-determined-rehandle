// 그림: 야드 미리보기 · 세트 부하 지도 · 시간별 막대 · 공통 Gantt (예전 화면의 그리기 코드를 그대로 옮김)
import {esc, fmt, M, TYPE_COLOR, CRANE_COLOR} from './core.js';

// 야드 위의 작업 위치 (bay 축, 위 = LC, 아래 = SC)
export function previewSVG(inst) {
  const n = Math.max(3, +inst.block.n_bay || 3);
  const W = 560, padL = 30, padR = 14, rowSC = 118, rowLC = 52, H = 166;
  const sx = b => padL + b / (n + 1) * (W - padL - padR);
  let g = '';
  for (let b = 0; b <= n + 1; b++) {
    const major = (b === 0 || b === n + 1 || (b % (n > 40 ? 10 : 5) === 0 && n + 1 - b >= 2));
    g += `<line x1="${sx(b)}" y1="24" x2="${sx(b)}" y2="${H - 18}" stroke="${major ? '#dfe4ea' : '#f1f3f6'}"/>`;
    if (major) g += `<text x="${sx(b)}" y="${H - 5}" font-size="10" fill="#6b7683" text-anchor="middle">${b}</text>`;
  }
  g += `<text x="${sx(0)}" y="15" font-size="10.5" fill="#6b7683">해측 TP</text>
        <text x="${sx(n + 1)}" y="15" font-size="10.5" fill="#6b7683" text-anchor="end">육측 TP</text>
        <text x="2" y="${rowLC + 4}" font-size="11.5" font-weight="700" fill="var(--lc)">LC</text>
        <text x="2" y="${rowSC + 4}" font-size="11.5" font-weight="700" fill="var(--sc)">SC</text>`;
  const draw = (seq, y, up) => {
    const stack = {};
    seq.filter(j => j.type !== 'BK').forEach((j, k) => {
      const lvl = stack[j.bay] = (stack[j.bay] || 0) + 1;
      const yy = y + (up ? -1 : 1) * (lvl - 1) * 9;
      const x = sx(+j.bay);
      (j.rh_d || []).forEach(d => {
        if (+d !== +j.bay) g += `<path d="M ${x} ${yy} Q ${(x + sx(+d)) / 2} ${yy + (up ? 16 : -16)} ${sx(+d)} ${yy}" fill="none" stroke="var(--t-rh)" stroke-dasharray="3 2"/>`;
      });
      g += `<circle cx="${x}" cy="${yy}" r="${j.r_c ? 6 : 4.5}" fill="${TYPE_COLOR[j.type] || '#999'}">
        <title>${esc(j.id)} (${j.type}) bay ${j.bay}${j.r_c ? ` · rehandle ${j.r_c}` : ''}${j.a != null ? ` · a=${j.a}` : ''} · 순서 ${k + 1}</title></circle>`;
      if (j.r_c) g += `<text x="${x}" y="${yy + 3.5}" font-size="9" fill="#fff" text-anchor="middle" font-weight="700">${j.r_c}</text>`;
    });
  };
  draw(inst.seq_lc, rowLC, true);
  draw(inst.seq_sc, rowSC, false);
  const legend = ['DS', 'LD', 'GI', 'GO'].map(t => `<span><i style="background:${TYPE_COLOR[t]}"></i>${t}</span>`).join('') +
    `<span>원 안 숫자 = rehandle 개수 · 점선 = 다른 bay 로 옮기는 rehandle</span>`;
  return `<div class="legend" style="padding:10px 12px 0">${legend}</div>
    <svg viewBox="0 0 ${W} ${H}" width="100%" style="display:block" role="img" aria-label="야드 bay 위의 작업 위치">${g}</svg>`;
}

// 세트 부하 지도: x = SC 부하, y = LC 부하
export const SET_COLOR = {'균형': '#3b6fe0', '극단': '#ea7a2c', '대규모': '#9333ea', '몰림': '#0e9f6e', '적하 비중': '#0284c7', '적하 RH': '#ca8a04', '선박 패턴': '#db2777',
  'L1': '#d92d20', 'L2': '#ea7a2c', 'L3': '#667085', 'L4': '#3b6fe0', 'R': '#9333ea', 'Q': '#0e9f6e'};
export const SET_TAG = {'균형': 'bal', '극단': 'ext', '대규모': 'big', '몰림': 'peak', '적하 비중': 'ldshare', '적하 RH': 'ldrh', '선박 패턴': 'vessel',
  'L1': 'gL1', 'L2': 'gL2', 'L3': 'gL3', 'L4': 'gL4', 'R': 'gR', 'Q': 'gQ'};
export function setPlot(rows, {peak = false, pick = null} = {}) {
  peak = peak && rows.some(r => r.rho_peak_sc != null);
  const X = r => peak ? r.rho_peak_sc : r.rho_sc, Y = r => peak ? r.rho_peak_lc : r.rho_lc;
  const W = 400, H = 300, L = 44, B = 36, T = 12, R = 12, lo = 0.2;
  const hi = Math.max(1.3, ...rows.map(r => Math.max(X(r) || 0, Y(r) || 0) + 0.1));
  const x = v => L + (Math.min(hi, Math.max(lo, v)) - lo) / (hi - lo) * (W - L - R);
  const y = v => H - B - (Math.min(hi, Math.max(lo, v)) - lo) / (hi - lo) * (H - B - T);
  const stp = hi > 2.2 ? 0.5 : 0.2, ticks = [];
  for (let t = Math.ceil(lo / stp) * stp; t <= hi + 1e-9; t += stp) ticks.push(+t.toFixed(1));
  let g = ticks.map(t => `<line x1="${x(t)}" y1="${T}" x2="${x(t)}" y2="${H - B}" stroke="#eceef1"/>
      <line x1="${L}" y1="${y(t)}" x2="${W - R}" y2="${y(t)}" stroke="#eceef1"/>
      <text x="${x(t)}" y="${H - B + 14}" font-size="10" text-anchor="middle" fill="#667">${t}</text>
      <text x="${L - 6}" y="${y(t) + 3}" font-size="10" text-anchor="end" fill="#667">${t}</text>`).join('');
  g += `<line x1="${x(1)}" y1="${T}" x2="${x(1)}" y2="${H - B}" stroke="#f3b4b4" stroke-dasharray="3 3"/>
        <line x1="${L}" y1="${y(1)}" x2="${W - R}" y2="${y(1)}" stroke="#f3b4b4" stroke-dasharray="3 3"/>
        <text x="${(L + W - R) / 2}" y="${H - 6}" font-size="11" text-anchor="middle" fill="#334">SC(해측) ${peak ? '가장 바쁜 1시간 부하' : '부하 ρ'}</text>
        <text x="12" y="${(T + H - B) / 2}" font-size="11" text-anchor="middle" fill="#334" transform="rotate(-90 12 ${(T + H - B) / 2})">LC(육측) ${peak ? '가장 바쁜 1시간 부하' : '부하 ρ'}</text>`;
  g += rows.map(r => `<circle data-sid="${esc(r.id)}" class="${pick === r.id ? 'on' : ''}" cx="${x(X(r)).toFixed(1)}" cy="${y(Y(r)).toFixed(1)}" r="5"
      fill="${SET_COLOR[r.group] || '#888'}" fill-opacity=".8"><title>${esc(r.name)} · ${peak ? '가장 바쁜 1시간' : '평균'} ${(+X(r)).toFixed(2)} / ${(+Y(r)).toFixed(2)}</title></circle>`).join('');
  return `<svg class="set-plot" viewBox="0 0 ${W} ${H}" role="img" aria-label="세트 인스턴스의 SC·LC 부하 분포">${g}</svg>`;
}
export function setSpark(r) {
  const a = r.hist_sc || [], b = r.hist_lc || [];
  if (!a.length) return '–';
  const mx = Math.max(1, ...a, ...b), n = a.length, W = Math.max(60, n * 7), bw = W / n;
  const bars = (h, y0, col, up) => h.map((v, i) => { const hh = 11 * v / mx;
    return `<rect x="${(i * bw + 0.5).toFixed(1)}" y="${(up ? y0 - hh : y0).toFixed(1)}" width="${(bw - 1).toFixed(1)}" height="${hh.toFixed(1)}" fill="${col}"/>`; }).join('');
  return `<svg width="${W}" height="26" viewBox="0 0 ${W} 26" aria-label="시간별 도착 수"><title>시간별 도착 수 (1시간 칸)\nSC: ${a.join(' ')}\nLC: ${b.join(' ')}</title>
    ${bars(a, 12, '#3b6fe0', true)}<line x1="0" y1="12.5" x2="${W}" y2="12.5" stroke="#ccd3dd"/>${bars(b, 13, '#e0703b', false)}</svg>`;
}
// 실데이터: 그날 블록의 시간별 본 작업 · rehandle 막대 (막대 = data-h)
export function hoursSVG(block) {
  const W = 560, H = 96, padL = 22, padB = 16, bw = (W - padL - 4) / 24;
  const rhOf = h => (h.rh ?? ((h.go_rh || 0) + (h.ld_rh || 0)));
  const mx = Math.max(1, ...block.hours.map(h => Math.max(h.main, rhOf(h))));
  const sy = v => (H - padB) - v / mx * (H - padB - 8);
  let g = '';
  block.hours.forEach((h, k) => {
    const x = padL + k * bw;
    g += `<g class="hbar" data-h="${k}" style="cursor:pointer">
      <rect x="${x}" y="0" width="${bw}" height="${H - padB}" fill="transparent"/>
      <rect x="${x + 1}" y="${sy(h.sc + h.lc)}" width="${bw * 0.5 - 1}" height="${(H - padB) - sy(h.sc + h.lc)}" fill="var(--ink-3)"/>
      <rect x="${x + bw * 0.5}" y="${sy(rhOf(h))}" width="${bw * 0.5 - 1}" height="${(H - padB) - sy(rhOf(h))}" fill="var(--t-rh)"/>
      <title>${k}시 · 본 작업 ${h.main} (SC ${h.sc} / LC ${h.lc}) · rehandle GO ${h.go_rh} / LD ${h.ld_rh || 0}</title></g>`;
    if (k % 3 === 0) g += `<text x="${x + bw / 2}" y="${H - 3}" font-size="9.5" fill="#6b7683" text-anchor="middle">${k}</text>`;
  });
  g += `<text x="2" y="10" font-size="9.5" fill="#6b7683">${mx}</text>`;
  return `<svg viewBox="0 0 ${W} ${H}" width="100%" style="max-width:640px;display:block" role="img" aria-label="시간별 작업 수">${g}</svg>`;
}

// ---------------------------------------------------------------- 공통 Gantt (모델별로 쌓아서 같은 시간 축)
function niceStep(T) {
  const raw = T / 10, mag = Math.pow(10, Math.floor(Math.log10(raw || 1)));
  const n = raw / mag;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * mag;
}
const PATTERN = `<defs>
  <pattern id="hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
    <rect width="6" height="6" fill="#ffffff" fill-opacity="0.0"/><line x1="0" y1="0" x2="0" y2="6" stroke="#fff" stroke-width="2.4" stroke-opacity="0.75"/></pattern></defs>`;

const MOVED = '#c026d3';      // 순서가 바뀐 본 작업 표시 색
export function ganttStack(rs) {
  const ok = rs.filter(r => (r.schedule || []).length);
  if (!ok.length) return '<div class="empty">그릴 스케줄이 없습니다.</div>';
  const T = Math.max(...ok.map(r => Math.max(...r.schedule.map(e => e.end))), 1);
  const legend = ['DS', 'LD', 'GI', 'GO'].map(t => `<span><i style="background:${TYPE_COLOR[t]}"></i>${t}</span>`).join('') +
    `<span><i style="background:${TYPE_COLOR.RH}"></i>rehandle (원래 크레인)</span>
     <span><i style="background:${TYPE_COLOR.AS}"></i>rehandle (반대편 지원)</span>
     ${ok.some(r => r.schedule.some(e => e.kind === 'BK')) ? `<span><i style="background:${TYPE_COLOR.BK}"></i>BK 크레인을 쓸 수 없는 시간</span>` : ''}
     <span>빗금 = 처리시간 안의 rehandle · ▲ = 트럭 도착</span>
     <span><i style="background:#fff;border:2.5px solid #d92d20;box-sizing:border-box"></i>자기 다음 트럭이 이미 와 있는데 한 지원</span>` +
    (ok.some(r => (M(r).replan_times || []).length) ? `<span><i style="background:#fff;border-left:2px dashed #7c3aed;box-sizing:border-box"></i>롤링 작업 투입 시점 (+n = 새 작업 수)</span>` : '');
  const anyMoved = ok.some(r => r.schedule.some(e => e.kind === 'main' && e.shift));
  const movedLegend = anyMoved ? `<span><i style="background:#fff;border:2.5px solid ${MOVED};box-sizing:border-box"></i>순서가 바뀐 본 작업 (←n = n칸 앞당김 · →n = n칸 뒤로)</span>
     <button class="btn sm movbtn" type="button" onclick="this.closest('.gstack').classList.toggle('focus-mov')">순서 바뀐 것만 강조</button>` : '';
  const anyPre = ok.some(r => Object.keys(preDone(r)).length);
  const preLegend = anyPre ? `<span><i style="background:#fff;border:2.5px solid #0e9f6e;box-sizing:border-box"></i>AGV 도착 전에 미리 한 적하 rehandle</span>
     <button class="btn sm prebtn" type="button" onclick="this.closest('.gstack').classList.toggle('focus-pre')">사전 수행만 강조</button>` : '';
  return `<div class="gstack"><div class="legend">${legend}${movedLegend}${preLegend}</div>` + ok.map(r => ganttSVG(r, T)).join('') + `</div>`;
}
export function preDone(result) {
  const sched = result.schedule || [], by = {};
  sched.forEach(e => { if (e.kind === 'main') by[e.task] = e; });
  const out = {};
  sched.forEach(e => {
    const par = by[e.parent];
    if (e.kind === 'RH' && par && par.job_type === 'LD' && e.start < par.ready - 1e-6)
      out[e.task] = {parent: par, a: par.ready, lead: par.ready - e.start, full: e.end <= par.ready + 1e-6};
  });
  return out;
}
function ganttSVG(result, T) {
  const sched = result.schedule, cranes = ['LC', 'SC'];
  const padL = 64, padR = 18, padT = 30, rowH = 44, barH = 24, W = 940, innerW = W - padL - padR;
  const sx = t => padL + (t / T) * innerW;
  const lateHelp = {};
  cranes.forEach(c => {
    const seq = sched.filter(e => e.crane === c).sort((a, b) => a.start - b.start);
    seq.forEach((e, k) => {
      if (e.kind !== 'RH' || !e.assisted) return;
      const nxt = seq.slice(k + 1).find(x => x.kind === 'main');
      if (nxt && nxt.ready <= e.start + 1e-6) lateHelp[e.task] = nxt;
    });
  });
  const nLate = Object.keys(lateHelp).length;
  const pre = preDone(result), preParents = new Set(Object.values(pre).map(v => v.parent.task));
  const Hs = M(result).ld_lookahead != null ? +M(result).ld_lookahead : (M(result).agv_info_min != null ? M(result).agv_info_min * 60 : null);
  const info = [];
  [...new Set(Object.values(pre).map(v => v.parent))].sort((p, q) => p.ready - q.ready).forEach(par => {
    info.push({par, a: par.ready, r0: Hs != null ? Math.max(0, par.ready - Hs) : par.ready});
  });
  const laneEnd = [];
  info.forEach(it => {
    let k = laneEnd.findIndex(end => sx(it.r0) > end + 6);
    if (k < 0) { k = laneEnd.length; laneEnd.push(0); }
    laneEnd[k] = sx(it.a) + 34; it.lane = k;
  });
  const laneH = 10, bandH = info.length ? 12 + laneEnd.length * laneH : 0;
  const rowTop = c => padT + cranes.indexOf(c) * rowH + (c === 'SC' ? bandH : 0);
  const rowY = c => rowTop(c) + (rowH - barH) / 2;
  const yEnd = padT + cranes.length * rowH + bandH, H = yEnd + 14;
  const laneY = k => padT + rowH + 8 + k * laneH;

  let g = PATTERN;
  const step = niceStep(T);
  for (let t = 0; t <= T + 1e-9; t += step)
    g += `<line x1="${sx(t)}" y1="${padT - 4}" x2="${sx(t)}" y2="${yEnd}" stroke="#eceef1"/>
          <text x="${sx(t)}" y="${padT - 8}" font-size="10" fill="#6b7683" text-anchor="middle">${+t.toFixed(2)}</text>`;
  if (bandH) g += `<rect x="${padL}" y="${padT + rowH + 1}" width="${innerW}" height="${bandH - 2}" fill="#f1faf6"/>
      <text x="${padL - 10}" y="${padT + rowH + bandH / 2 + 3}" font-size="9.5" fill="#0b7a55" text-anchor="end" font-weight="700">AGV 정보</text>`;
  const rt = M(result).replan_times || [], ra = M(result).replan_added || [];
  rt.forEach((t, k) => {
    if (t > T + 1e-9) return;
    const xx = sx(t), few = rt.length <= 40;
    g += `<g><line x1="${xx}" y1="${padT - 2}" x2="${xx}" y2="${yEnd}" stroke="#7c3aed" stroke-opacity="${few ? 0.55 : 0.3}" stroke-dasharray="3 3"/>
      <path d="M ${xx - 4} ${padT - 2} l 8 0 l -4 6 z" fill="#7c3aed"><title>투입 ${k + 1}: ${fmt(t)} · 새 작업 ${ra[k] ?? '?'}개</title></path>
      ${few && (ra[k] || 0) > 0 ? `<text x="${xx + 3}" y="${yEnd + 11}" font-size="9" fill="#7c3aed">+${ra[k]}</text>` : ''}</g>`;
  });
  cranes.forEach(c => {
    const y = rowY(c);
    g += `<text x="${padL - 10}" y="${y + barH / 2 + 4}" font-size="12" fill="${CRANE_COLOR[c]}" text-anchor="end" font-weight="700">${c}</text>
          <line x1="${padL}" y1="${rowTop(c) + rowH}" x2="${W - padR}" y2="${rowTop(c) + rowH}" stroke="#f0f2f4"/>`;
    sched.filter(e => e.crane === c).forEach(e => {
      const x = sx(e.start), w = Math.max(sx(e.end) - sx(e.start), 2);
      const fill = e.kind === 'RH' ? (e.assisted ? TYPE_COLOR.AS : TYPE_COLOR.RH) : (TYPE_COLOR[e.job_type] || '#888');
      const pv = pre[e.task];
      const sh = e.kind === 'main' ? (e.shift || 0) : 0;      // 순서가 바뀐 칸 수 (음수 = 앞당김)
      const tip = `${e.task}  ${e.o}→${e.d}\nstart ${fmt(e.start)} / end ${fmt(e.end)} / dur ${fmt(e.duration)}` +
        (e.rh_time ? `\n포함 rehandle ${fmt(e.rh_time)}` : '') + (e.assisted ? `\n${e.home} 의 rehandle 을 ${e.crane} 가 대신함` : '') +
        (e.kind === 'main' ? `\n트럭 도착 ${fmt(e.ready)} → 출발 ${fmt(e.truck_out)} (대기 ${fmt(e.truck_out - e.ready)})` : '') +
        (lateHelp[e.task] ? `\n⚠ ${e.crane} 의 다음 작업 ${lateHelp[e.task].task} 트럭이 ${fmt(lateHelp[e.task].ready)} 에 이미 도착 → 그 트럭을 기다리게 하며 지원` : '') +
        (sh ? `\n⇄ 순서 바뀜: 주어진 순서 ${e.orig_seq}번째 → 실제 ${e.orig_seq + sh}번째 (${Math.abs(sh)}칸 ${sh < 0 ? '앞당김' : '뒤로'})` : '') +
        (pv ? `\n✔ AGV(${pv.parent.task}) 도착 ${fmt(pv.a)} 보다 ${(pv.lead / 60).toFixed(1)}분 먼저 시작 — ${pv.full ? '도착 전에 끝냄' : '도착 뒤까지 이어짐'}` : '');
      const isPre = !!pv || (e.kind === 'main' && preParents.has(e.task)), pc = (isPre ? ' pre' : '') + (sh ? ' mov' : '');
      g += `<g><rect class="gbar${pc}" x="${x}" y="${y}" width="${w}" height="${barH}" rx="3" fill="${fill}" fill-opacity="0.92"><title>${esc(tip)}</title></rect>`;
      if (e.kind === 'RH' || e.rh_time > 0) {
        const hw = e.kind === 'RH' ? w : Math.max(sx(e.start + e.rh_time) - x, 1);
        g += `<rect class="gov${pc}" x="${x}" y="${y}" width="${hw}" height="${barH}" rx="3" fill="url(#hatch)" pointer-events="none"/>`;
      }
      if (lateHelp[e.task]) g += `<rect class="gov${pc}" x="${x - 2}" y="${y - 2}" width="${w + 4}" height="${barH + 4}" rx="4" fill="none" stroke="#d92d20" stroke-width="2.5" pointer-events="none"/>`;
      else if (e.assisted && !pv) g += `<rect class="gov" x="${x - 1}" y="${y - 1}" width="${w + 2}" height="${barH + 2}" rx="4" fill="none" stroke="${TYPE_COLOR.AS}" stroke-width="1.5"/>`;
      if (sh) g += `<rect class="gov mov" x="${x - 1.5}" y="${y - 1.5}" width="${w + 3}" height="${barH + 3}" rx="4" fill="none" stroke="${MOVED}" stroke-width="2.5" pointer-events="none"/>
        <text class="gov mov" x="${x + w / 2}" y="${y - 3.5}" font-size="9.5" font-weight="700" fill="${MOVED}" text-anchor="middle" pointer-events="none">${sh < 0 ? '←' + (-sh) : '→' + sh}</text>`;
      if (pv) g += `<rect class="gov pre" x="${x + 1}" y="${y + 1}" width="${Math.max(w - 2, 1)}" height="${barH - 2}" rx="3" fill="none" stroke="#0e9f6e" stroke-width="2.5"${pv.full ? '' : ' stroke-dasharray="4 2"'} pointer-events="none"/>`;
      if (w > 36) g += `<text class="gov${pc}" x="${x + w / 2}" y="${y + barH / 2 + 4}" font-size="10" fill="${e.kind === 'BK' ? '#3d4652' : '#fff'}" text-anchor="middle" pointer-events="none">${esc(e.kind === 'RH' ? e.task.replace(/^.*_(r\d+)$/, '$1') : e.task)}</text>`;
      g += `</g>`;
      if (e.kind === 'main' && e.ready > 0)
        g += `<path class="gtri${pc}" d="M ${sx(e.ready)} ${y + barH + 2} l -4 7 l 8 0 z" fill="${TYPE_COLOR[e.job_type] || '#888'}"><title>${esc(e.task)} 트럭 도착 ${fmt(e.ready)}</title></path>`;
    });
  });
  info.forEach(it => {
    const ly = laneY(it.lane), xr = sx(it.r0), xa = sx(it.a), ySC = rowY('SC');
    g += `<g class="gtri pre">
      <line x1="${xr}" y1="${ly}" x2="${xa}" y2="${ly}" stroke="#0e9f6e" stroke-width="1.8"/>
      ${Hs != null ? `<path d="M ${xr} ${ly - 4} l 4 4 l -4 4 l -4 -4 z" fill="#0e9f6e"><title>${esc(it.par.task)} AGV 정보 공개 ${fmt(it.r0)}</title></path>` : ''}
      <path d="M ${xa} ${ly + 4} l -4 -7 l 8 0 z" fill="#0e9f6e"><title>${esc(it.par.task)} AGV 도착 ${fmt(it.a)}</title></path>
      <path d="M ${xa} ${ly + 4} C ${xa} ${(ly + ySC) / 2}, ${sx(it.par.start)} ${(ly + ySC) / 2}, ${sx(it.par.start)} ${ySC}" fill="none" stroke="#0e9f6e" stroke-width="1" stroke-dasharray="2 2"/>
      <text x="${xa + 5}" y="${ly + 3}" font-size="8.5" fill="#0b7a55">${esc(it.par.task)}</text></g>`;
  });
  Object.entries(pre).forEach(([tid, v]) => {
    const it = info.find(q => q.par === v.parent), e = sched.find(x => x.task === tid);
    const x1 = sx(e.end), y1 = rowY(e.crane) + (e.crane === 'LC' ? barH : 0), x2 = sx(v.a), y2 = laneY(it.lane);
    g += `<path class="gtri pre" d="M ${x1} ${y1} C ${x1} ${(y1 + y2) / 2}, ${x2} ${(y1 + y2) / 2}, ${x2} ${y2}" fill="none" stroke="#0e9f6e" stroke-width="1.2" stroke-dasharray="3 2" pointer-events="none"/>`;
  });
  const preList = Object.values(pre), nPre = preList.length, nFull = preList.filter(v => v.full).length;
  const nLdRh = sched.filter(e => e.kind === 'RH' && (sched.find(x => x.task === e.parent) || {}).job_type === 'LD').length;
  const m = M(result);
  const nMoved = sched.filter(e => e.kind === 'main' && e.shift).length;
  return `<div class="ghead"><b>${esc(result.label)}</b>
      <span class="muted">makespan <b>${fmt(result.makespan)}</b> · Σ 트럭 대기 <b>${fmt(m.truck_wait_sum)}</b>
      (AGV ${fmt(m.truck_wait_internal)} · 외부트럭 ${fmt(m.truck_wait_external)})${m.n_rehandles ? ` · 지원 rehandle ${m.n_assisted || 0}/${m.n_rehandles}` : ''}
      ${nLdRh ? ` · <span style="color:#0b7a55">AGV 도착 전 적하 rehandle <b>${nPre}</b>/${nLdRh}${nPre ? ` (도착 전 완료 ${nFull})` : ''}</span>` : ''}
      ${nMoved ? ` · <span style="color:${MOVED}">순서가 바뀐 본 작업 <b>${nMoved}</b>${m.n_swaps != null ? ` (바꾼 쌍 ${m.n_swaps})` : ''}</span>` : ''}
      ${(m.replan_times || []).length ? ` · <span style="color:#7c3aed">투입 ${m.replan_times.length}번</span>` : ''}
      ${m.n_assisted ? ` · <span style="color:#d92d20">자기 트럭 기다리게 한 지원 <b>${nLate}</b></span>` : ''}</span></div>
    <div style="overflow-x:auto"><svg viewBox="0 0 ${W} ${H}" width="100%" style="min-width:640px;display:block">${g}</svg></div>`;
}
