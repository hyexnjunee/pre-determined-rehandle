// 결과 화면 (실행 ③ 단계와 결과 보관함이 같이 씀): 결론 한 줄 + 핵심 숫자 → 탭(비교표 · 개선 자세히 · 재생 · Gantt · 노트북 그림 · 상세 · 로그)
import {$, $$, api, esc, fmt, pct, sgnPct, clsPct, statusPill, typeChip, M, BASE, VAR, LBL, bkGroups, bkInterleave,
        BK_LABEL, BK_NOTE, CRANE_COLOR, methodInfo} from './core.js';
import {ganttStack, preDone} from './charts.js';
import {replayHTML, bindReplay, waitBarsHTML, metricTableHTML} from './replay.js';

const ROLL_PAIR = {rolling_coop: 'coop', rolling_coop_swap: 'coop_swap', rolling_baseline: 'baseline', rolling_rule_ls: 'rule_ls', rolling_rule_ls_swap: 'rule_ls_swap'};
const ROLL_COOP = ['rolling_coop', 'rolling_coop_swap', 'rolling_rule_ls', 'rolling_rule_ls_swap'];
const IS_BASE = k => k === 'baseline' || k === 'rolling_baseline';
const TABS = [['cmp', '비교표'], ['gain', '개선 자세히'], ['play', '재생'], ['gantt', 'Gantt'], ['fig', '노트북 그림'], ['det', '상세 · 로그']];
const UI = {tab: 'cmp', det: 0, fig: 0, figCmp: false, figL: null, figR: null, mv: null};

// 같은 모드 안에서 이 모델의 비교 기준: 정적 → 비교군, 롤링 → 롤링 비교군 (없으면 협업 없음, 그것도 없으면 정적 비교군)
function refOf(r, rs) {
  const k = BASE(r), find = key => rs.find(x => BASE(x) === key && x.makespan != null);
  if (IS_BASE(k)) return null;
  if (M(r).rolling || k.startsWith('rolling_')) {
    if (k !== 'rolling_nohelp' && find('rolling_baseline')) return {r: find('rolling_baseline'), name: '롤링 비교군 대비'};
    if (ROLL_COOP.includes(k) && find('rolling_nohelp')) return {r: find('rolling_nohelp'), name: '롤링 협업 없음 대비'};
  }
  return find('baseline') ? {r: find('baseline'), name: '비교군 (사전 정보 없음) 대비'} : null;
}

// ---------------------------------------------------------------- 결론 한 줄 · 읽을 때 알아둘 것
// ver2: 목적이 makespan 인 실행은 핵심 숫자 · 결론을 makespan 으로 보여 준다 (대기 합 목적이면 예전처럼 Σ 트럭 대기)
const KPI = {key: 'truck_wait_sum', name: 'Σ 트럭 대기', josa: '를'};
function setKPI(rs) { const mk = rs.some(r => r.objective_name === 'makespan');
  KPI.key = mk ? 'makespan' : 'truck_wait_sum'; KPI.name = mk ? 'makespan' : 'Σ 트럭 대기'; KPI.josa = mk ? '을' : '를'; }
const V = r => KPI.key === 'makespan' ? r.makespan : M(r).truck_wait_sum;
function conclusion(rs) {
  setKPI(rs);
  const groups = bkGroups(rs), best = g => { let b = null;
    g.rs.forEach(r => { if (r.makespan == null) return; const ref = refOf(r, g.rs); if (!ref) return;
      const d = pct(V(ref.r), V(r)); if (d != null && (!b || d > b.d)) b = {r, ref, d}; });
    return b; };
  const g0 = groups[0], b = g0 && best(g0);
  if (!b) { const any = rs.find(r => r.makespan != null);
    return {title: '핵심 숫자', sub: any ? '비교군과 다른 모델을 같이 돌리면 여기에 결론이 한 줄로 나옵니다.' : ''}; }
  const mode = g0.v ? ` · ${g0.label} 기준` : '';
  if (b.d <= 0.05) return {title: `비교 기준보다 ${KPI.name}${KPI.josa} 줄인 모델이 없다`, sub: `가장 나은 ${LBL(b.r)} 도 ${b.ref.name} ${sgnPct(b.d)}${mode}`};
  let other = '';
  if (groups[1]) { const r2 = groups[1].rs.find(x => BASE(x) === BASE(b.r) && x.makespan != null), ref2 = r2 && refOf(r2, groups[1].rs);
    const d2 = ref2 ? pct(V(ref2.r), V(r2)) : null;
    if (d2 != null) other = ` · ${groups[1].label} 으로는 ${sgnPct(d2)}`; }
  return {title: `가장 많이 줄인 모델은 ${LBL(b.r)} — ${KPI.name} ${b.d.toFixed(1)}% 감소`,
    sub: `${b.ref.name} ${fmt(V(b.ref.r))} → ${fmt(V(b.r))} s${mode}${other}`};
}
function caveatsHTML(rs, act) {
  const hard = [], soft = [];
  rs.forEach(r => {
    const m = M(r), st = String(r.status || '').toUpperCase();
    if (r.makespan == null) hard.push(`${r.label}: 풀지 못함 (${r.status || '상태 없음'}). 이 모델은 비교에서 빠져 있습니다.`);
    else if (!m.rolling && r.mip_gap != null && r.mip_gap > 1e-6) hard.push(`${r.label}: 시간 제한 안에 최적을 증명하지 못했습니다 (gap ${(r.mip_gap * 100).toFixed(2)}%). 더 좋은 해가 있을 수 있습니다.`);
    else if (st.includes('TIME')) hard.push(`${r.label}: 시간 제한에 걸려 그때까지 찾은 해입니다.`);
    const fb = [m.fallback_plans && `대체 계획 ${m.fallback_plans}번`, m.truncated_replans && `범위가 잘린 재계획 ${m.truncated_replans}번`, m.fast_replans && `빠른 재계획 ${m.fast_replans}번`].filter(Boolean);
    if (fb.length) hard.push(`${r.label}: ${fb.join(' · ')} — 재계획 일부가 평소와 다르게 돌았습니다.`);
  });
  if (rs.some(r => M(r).rolling || /HEURISTIC/i.test(String(r.status)))) soft.push('휴리스틱 · 롤링 결과는 최적이 증명된 값이 아닙니다. MIP 와 차이는 비교표의 MIP 대비에서 봅니다.');
  if (rs.some(r => VAR(r) === 'main')) soft.push('본 작업만 = 같은 인스턴스에서 BK(크레인을 쓸 수 없는 시간)를 뺀 가상 시뮬레이션입니다. 실제 운영과 견줄 때는 BK 포함을 봅니다.');
  if (act && act.truck_wait_sum != null) soft.push('실제 기록에는 모형에 없는 작업도 섞여 있어, 실제 기록 대비는 재현 정도를 보는 참고용입니다.');
  soft.push('비교 기준은 비교군 (협업 없음 · 순서 고정 · 사전 정보 없음) 입니다. makespan 은 마지막 차량의 도착이 정하는 경우가 많아, 한가한 인스턴스에서는 모델 간 차이가 0 일 수 있습니다.');
  const li = (a, c) => a.map(t => `<li class="${c}">${esc(t)}</li>`).join('');
  return `<details class="fold caveat"${hard.length ? ' open' : ''}><summary>읽을 때 알아둘 것 <span class="note">${hard.length ? `확인할 것 ${hard.length}가지 포함 ` : ''}${hard.length + soft.length}가지</span></summary>
    <ul>${li(hard, 'hard')}${li(soft, '')}</ul></details>`;
}

// ---------------------------------------------------------------- 핵심 숫자
function headlineHTML(rs, act) {
  setKPI(rs);
  const groups = bkGroups(rs), multi = groups.length > 1;
  const keys = [...new Set(rs.map(BASE))];
  const pickIn = (g, k) => g.rs.find(r => BASE(r) === k && r.makespan != null);
  const vals = [];
  keys.forEach(k => groups.forEach(g => { const r = pickIn(g, k); const ref = r && refOf(r, g.rs);
    if (ref) vals.push(Math.abs(pct(V(ref.r), V(r)) || 0)); }));
  const scale = Math.max(10, ...vals);
  const dg = g => multi ? ` data-g="${esc(g.label)}"` : '';
  const cell = (g, k) => {
    const r = pickIn(g, k);
    if (!r) return `<td class="cell muted"${dg(g)}>${g.rs.some(x => BASE(x) === k) ? '풀지 못함' : '–'}</td>`;
    const ref = refOf(r, g.rs);
    if (!ref) return `<td class="cell"${dg(g)}><div class="big">${fmt(V(r))}</div><div class="ft">${KPI.name} (s)${act && act.truck_wait_sum ? ` · 실제 기록 대비 ${(v => (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v).toFixed(1) + '%')(100 * (V(r) - act.truck_wait_sum) / act.truck_wait_sum)}` : ''}</div></td>`;
    const d = pct(V(ref.r), V(r)), w = Math.min(50, Math.abs(d || 0) / scale * 50);
    const bar = d == null ? '' : (d >= 0 ? `<i class="good" style="right:50%;width:${w}%"></i>` : `<i class="bad" style="left:50%;width:${w}%"></i>`);
    return `<td class="cell"${dg(g)}><div class="big ${clsPct(d)}">${sgnPct(d)}</div><div class="dv">${bar}</div>
      <div class="ft">${fmt(V(ref.r))} → ${fmt(V(r))} s</div></td>`;
  };
  const anyRef = keys.some(k => groups.some(g => { const r = pickIn(g, k); return r && refOf(r, g.rs); }));
  const row = (k, base) => {
    const any = groups.map(g => pickIn(g, k)).find(Boolean) || rs.find(r => BASE(r) === k);
    const ref = groups.map(g => { const r = pickIn(g, k); return r && refOf(r, g.rs); }).find(Boolean);
    return `<tr class="${base ? 'base' : ''}"><td class="who"><b>${esc(LBL(any))}</b><span>${base ? '기준 · ' + KPI.name : ref ? esc(ref.name) : ''}</span></td>
      ${groups.map(g => cell(g, k)).join('')}</tr>`;
  };
  const bases = keys.filter(IS_BASE), others = keys.filter(k => !IS_BASE(k));
  const actRow = act && act.truck_wait_sum ? `<tr class="base"><td class="who"><b>실제 기록</b><span>같은 구간에서 실제로 생긴 Σ 트럭 대기</span></td>
      ${groups.map(g => `<td class="cell"${dg(g)}><div class="big">${fmt(act.truck_wait_sum)}</div><div class="ft">s</div></td>`).join('')}</tr>` : '';
  return `<table class="hl"><thead><tr><th>${anyRef ? `비교 기준 대비 ${KPI.name} 변화 (− 는 줄어듦)` : KPI.name}</th>
      ${groups.map(g => `<th>${multi || g.v ? esc(g.label) : ''}</th>`).join('')}</tr></thead>
    <tbody>${others.map(k => row(k, false)).join('')}${bases.map(k => row(k, true)).join('')}${actRow}</tbody></table>`;
}

// ---------------------------------------------------------------- 비교표
function mipCmp(r) {
  const m = M(r);
  if (m.comparison_note) return `<span class="muted" title="${esc(m.comparison_note)}">조건 다름</span>`;
  if (!m.reference_method) return '–';
  const ref = methodInfo(m.reference_method).short || m.reference_method;
  const v = m.rpd_pct != null ? `RPD ${m.rpd_pct.toFixed(2)}%` : (m.incumbent_deviation_pct != null ? `편차 ${m.incumbent_deviation_pct.toFixed(2)}%` : '–');
  const sp = m.wall_speedup != null ? ` · ×${m.wall_speedup >= 10 ? m.wall_speedup.toFixed(0) : m.wall_speedup.toFixed(1)}` : '';
  return `<span title="기준 ${esc(ref)} (${esc(m.reference_status || '')})">${v}${sp}<br><span class="muted">vs ${esc(ref)}</span></span>`;
}
function vsActual(r, act) {
  if (r.makespan == null) return '–';
  const p = (x, a) => (x == null || !a) ? null : 100 * (x - a) / a;
  const sg = v => v == null ? '–' : (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v).toFixed(1) + '%';
  const w = p(M(r).truck_wait_sum, act.truck_wait_sum), ms = p(r.makespan, act.makespan);
  const c = v => v == null ? '' : (Math.abs(v) <= 15 ? 'good' : 'warnc');
  return `<span title="트럭 대기 ${fmt(M(r).truck_wait_sum)} vs 실제 ${fmt(act.truck_wait_sum)} · makespan ${fmt(r.makespan)} vs ${fmt(act.makespan)}">대기 <b class="${c(w)}">${sg(w)}</b><br>ms <b class="${c(ms)}">${sg(ms)}</b></span>`;
}
function compareTableHTML(rs, act) {
  const hasAct = !!(act && act.makespan != null && act.truck_wait_sum != null);
  const groups = bkGroups(rs), multi = groups.length > 1 || !!(groups[0] && groups[0].v);
  const ncol = 15 + (hasAct ? 1 : 0);
  const body = groups.map(g => {
    const ok = g.rs.filter(r => r.makespan != null);
    const minIfDiff = v => (v.length > 1 && Math.min(...v) < Math.max(...v)) ? Math.min(...v) : null;
    const bestMs = minIfDiff(ok.map(r => r.makespan));
    const bestOf = k => minIfDiff(ok.map(r => M(r)[k]).filter(v => typeof v === 'number'));
    const bTw = bestOf('truck_wait_sum'), bGw = bestOf('go_wait_sum');
    const B = (r, k, b) => M(r)[k] === b ? 'best' : '';
    const hdr = multi ? `<tr class="grp"><td colspan="${ncol}">${esc(g.label)} <span class="note">${esc(BK_NOTE[g.v] || '')}</span></td></tr>` : '';
    return hdr + g.rs.map(r => `<tr>
      <td class="name">${esc(multi ? LBL(r) : r.label)}</td><td>${statusPill(r.status)}</td>
      <td class="num ${r.makespan === bestMs ? 'best' : ''}">${fmt(r.makespan)}</td>
      <td class="num ${B(r, 'truck_wait_sum', bTw)}">${fmt(M(r).truck_wait_sum)}</td>
      <td class="num">${fmt(M(r).truck_wait_internal)}</td><td class="num">${fmt(M(r).truck_wait_external)}</td>
      <td class="num ${B(r, 'go_wait_sum', bGw)}">${fmt(M(r).go_wait_sum)}</td>
      ${hasAct ? `<td class="num small">${vsActual(r, act)}</td>` : ''}
      <td class="num">${M(r).n_rehandles != null ? `${M(r).n_assisted || 0} / ${M(r).n_rehandles}` : '–'}</td>
      <td class="num small">${mipCmp(r)}</td>
      <td class="num">${fmt(r.objective)}</td><td class="num">${fmt(r.best_bound)}</td>
      <td class="num">${r.mip_gap == null ? '–' : (r.mip_gap * 100).toFixed(2) + '%'}</td>
      <td class="num">${fmt(r.solve_time)}</td><td class="num">${fmt(r.num_vars)}</td><td class="num">${fmt(r.num_constraints)}</td></tr>`).join('');
  }).join('');
  const actRow = hasAct ? `<tr class="ref"><td>실제 기록 (참고)</td><td><span class="pill mute">기록</span></td>
      <td class="num">${fmt(act.makespan)}</td><td class="num">${fmt(act.truck_wait_sum)}</td><td class="num">${fmt(act.truck_wait_internal)}</td>
      <td class="num">${fmt(act.truck_wait_external)}</td><td class="num">${fmt(act.go_wait_sum)}</td><td class="num small">기준</td>
      <td colspan="${ncol - 8}" class="small" style="white-space:normal;min-width:260px">${esc(act.note || '')}</td></tr>` : '';
  return `<div class="tblwrap"><table class="tbl"><thead><tr>
      <th>모델</th><th>상태</th><th class="num">makespan</th><th class="num">Σ 트럭 대기</th><th class="num">AGV (DS·LD)</th>
      <th class="num">외부트럭 (GI·GO)</th><th class="num">GO 만</th>${hasAct ? '<th class="num" title="(방법 − 실제) / 실제">실제 기록 대비</th>' : ''}
      <th class="num" title="반대편 크레인이 대신한 rehandle / 전체">지원 rehandle</th><th class="num">MIP 대비</th><th class="num">목적값</th>
      <th class="num">bound</th><th class="num">gap</th><th class="num">풀이 (s)</th><th class="num">변수</th><th class="num">제약</th></tr></thead>
    <tbody>${body}${actRow}</tbody></table></div>`;
}
// BK 포함 vs 본 작업만: 모델 × 두 시뮬레이션
function bkPairHTML(rs, act) {
  const g = Object.fromEntries(bkGroups(rs).map(x => [x.v, x.rs]));
  if (!g.bk || !g.main) return '';
  const pick = (v, k) => g[v].find(r => BASE(r) === k && r.makespan != null);
  const keys = [...new Set(rs.map(BASE))].filter(k => pick('bk', k) || pick('main', k));
  const hasAct = !!(act && act.truck_wait_sum);
  const tw = r => r ? M(r).truck_wait_sum : null;
  const ch = (x, b) => (x == null || !b) ? null : 100 * (x - b) / b;
  const sg = v => v == null ? '–' : (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v).toFixed(1) + '%';
  const refCell = (v, k, c = '') => { const r = pick(v, k); const ref = r && refOf(r, g[v]);
    if (!ref) return `<td class="num muted ${c}">–</td>`; const d = pct(tw(ref.r), tw(r));
    return `<td class="num ${c}" title="${esc(ref.name)}"><b class="${clsPct(d)}">${sgnPct(d)}</b></td>`; };
  const actCell = (v, k, c = '') => { const r = pick(v, k); if (!r) return `<td class="num ${c}">–</td>`; const d = ch(tw(r), act.truck_wait_sum);
    return `<td class="num ${c}"><b class="${d == null ? '' : (Math.abs(d) <= 15 ? 'good' : 'warnc')}">${sg(d)}</b></td>`; };
  const rows = keys.map(k => { const a = pick('bk', k), b = pick('main', k), up = ch(tw(a), tw(b));
    return `<tr><td class="name">${esc(LBL(a || b))}</td><td class="num">${fmt(tw(a))}</td><td class="num">${fmt(tw(b))}</td>
      <td class="num"><b class="${up > 0.05 ? 'warnc' : ''}">${sg(up)}</b></td>
      ${hasAct ? actCell('bk', k) + actCell('main', k) : ''}${refCell('bk', k)}${refCell('main', k)}</tr>`; }).join('');
  return `<div class="sect"><div class="sect-h">BK 포함 vs 본 작업만 <span class="note">같은 인스턴스를 두 시뮬레이션으로. BK 몫 = 크레인을 쓸 수 없는 시간 때문에 늘어난 대기</span></div>
    <div class="tblwrap"><table class="tbl"><thead>
      <tr><th></th><th class="num" colspan="3" style="text-align:center">Σ 트럭 대기 (s)</th>${hasAct ? '<th class="num" colspan="2" style="text-align:center">실제 기록 대비</th>' : ''}<th class="num" colspan="2" style="text-align:center">같은 모드 기준 대비</th></tr>
      <tr><th>모델</th><th class="num">BK 포함</th><th class="num">본 작업만</th><th class="num">BK 몫</th>${hasAct ? '<th class="num">BK 포함</th><th class="num">본 작업만</th>' : ''}<th class="num">BK 포함</th><th class="num">본 작업만</th></tr>
    </thead><tbody>${rows}</tbody></table></div></div>`;
}

// ---------------------------------------------------------------- 개선 자세히
function rollingCards(r, rs) {
  const m = M(r), sched = r.schedule || [];
  const mins = s => s == null ? '–' : (s / 60).toFixed(1) + '분';
  const H = m.ld_lookahead != null ? +m.ld_lookahead : (m.agv_info_min || 0) * 60, E = (m.et_info_min || 0) * 60;
  const ts = m.replan_times || [], added = m.replan_added || [];
  const mode = m.replan_mode === '일정 간격' ? `${m.replan_interval_min}분 간격` : '새 정보마다';
  const avgAdd = added.length ? (added.reduce((a, b) => a + b, 0) / added.length).toFixed(1) : '–';
  const preMap = preDone(r), pre = Object.values(preMap), nFull = pre.filter(v => v.full).length;
  const preByLC = Object.keys(preMap).filter(t => (sched.find(x => x.task === t) || {}).assisted).length;
  const ldRh = sched.filter(e => e.kind === 'RH' && (sched.find(x => x.task === e.parent) || {}).job_type === 'LD').length;
  const lead = pre.length ? pre.reduce((a, v) => a + v.lead, 0) / pre.length : null;
  const ets = sched.filter(e => e.kind === 'main' && (e.job_type === 'GI' || e.job_type === 'GO'));
  const delay = ets.map(e => { const t = ts.find(t => t >= e.ready - E - 1e-6); return t == null ? 0 : Math.max(0, t - e.ready); });
  const dSum = delay.reduce((a, b) => a + b, 0), dAvg = delay.length ? dSum / delay.length : 0;
  const pk = ROLL_PAIR[BASE(r)], st = pk && rs.find(x => BASE(x) === pk && x.makespan != null && !M(x).rolling);
  let infoBox = '';
  if (st) {
    const ms = M(st), loss = ms.truck_wait_sum ? 100 * (m.truck_wait_sum - ms.truck_wait_sum) / ms.truck_wait_sum : null;
    infoBox = `<div class="box"><div class="k">정보를 다 아는 정적 ${esc(LBL(st))} 대비</div>
      <div class="v ${loss == null ? '' : (loss > 0.05 ? 'bad' : (loss < -0.05 ? 'good' : ''))}">${loss == null ? '–' : (loss > 0 ? '+' : loss < 0 ? '−' : '') + Math.abs(loss).toFixed(1) + '%'}</div>
      <div class="sub">${fmt(ms.truck_wait_sum)} → ${fmt(m.truck_wait_sum)} · + 면 정보를 늦게 알아 잃은 몫</div></div>`;
  }
  const inner = m.inner_status ? Object.entries(m.inner_status).map(([k, v]) => `${k} ${v}`).join(' · ') : '';
  return `<div class="cards">
    <div class="box"><div class="k">정보 · 작업 투입</div><div class="v" style="font-size:15px;margin-top:6px">${esc(mode)} · ${ts.length}번</div>
      <div class="sub">AGV ${(H / 60).toFixed(0)}분 전 · 외부트럭 ${E ? (E / 60).toFixed(0) + '분 전' : '도착 시'} 공개 · 투입당 작업 ${avgAdd}개</div></div>
    <div class="box"><div class="k">AGV 도착 전에 시작한 적하 rehandle</div><div class="v">${pre.length} <span class="sub">/ ${ldRh}</span></div>
      <div class="sub">${m.rh_in_job ? '비교군: rehandle 은 본 작업 안에서 (미리 못 함)' : pre.length ? `도착 전 완료 ${nFull} · 평균 ${mins(lead)} 앞서 · LC 가 대신 ${preByLC}개` : '미리 한 적하 rehandle 없음'}</div></div>
    <div class="box"><div class="k">외부트럭 투입 대기 (다음 투입까지)</div><div class="v">${mins(dAvg)}</div>
      <div class="sub">트럭 ${ets.length}대 합 ${fmt(dSum)} s${m.replan_mode === '일정 간격' ? '' : ' (새 정보마다 투입이면 0)'}</div></div>
    ${infoBox}
    <div class="box"><div class="k">재계획 · 실행 보정</div><div class="v" style="font-size:15px;margin-top:6px">${m.replans ?? '–'}번 · ${fmt(m.inner_time)} s</div>
      <div class="sub">${inner ? esc(inner) + ' · ' : ''}간섭으로 늦춘 작업 ${m.delayed_in_execution ?? 0}개${m.freeze_tasks ? ` · 동결 ${m.frozen_tasks ?? 0}개` : ''}</div></div>
  </div>${ts.length ? `<details class="fold" style="margin-top:10px"><summary>작업 투입 · 재계획 기록 <span class="note">${ts.length}번</span></summary>
    <div class="scroll" style="max-height:260px;margin-top:8px"><table class="tbl"><thead><tr><th class="num">#</th><th class="num">시각 (s)</th><th class="num">분</th><th class="num">새로 들어온 작업</th><th class="num">앞 투입과 간격 (s)</th></tr></thead>
    <tbody>${ts.map((t, i) => `<tr><td class="num">${i + 1}</td><td class="num">${fmt(t)}</td><td class="num">${(t / 60).toFixed(1)}</td><td class="num">${added[i] ?? '–'}</td><td class="num">${i ? fmt(t - ts[i - 1]) : '–'}</td></tr>`).join('')}</tbody></table></div></details>` : ''}`;
}
function gainGroupHTML(rs) {
  const others = rs.filter(r => !IS_BASE(BASE(r)) && r.makespan != null);
  if (!others.length) return '<div class="empty">비교군과 함께 돌리면 비교군 대비 개선이 여기에 나옵니다.</div>';
  const cell = (b, x) => { const d = pct(b, x);
    return `<td class="num"><span class="v ${clsPct(d)}">${sgnPct(d)}</span><span class="ft">${fmt(b)} → ${fmt(x)}</span></td>`; };
  const dash = n => Array.from({length: n}, () => '<td class="num muted">–</td>').join('');
  const rows = others.map(r => {
    const m = M(r), ref = refOf(r, rs);
    const assist = `<td class="num"><span class="v">${m.n_assisted || 0}<span class="muted" style="font-size:12px;font-weight:500"> / ${m.n_rehandles || 0}</span></span>
      <span class="ft">SC가 ${(m.assisted_by || {}).SC || 0} · LC가 ${(m.assisted_by || {}).LC || 0}</span></td>`;
    const ov = `<td class="num"><span class="v" style="font-size:13.5px">${m.n_assisted ? `${fmt(m.assist_overlap)} / ${fmt(m.assist_home_wait)}` : '–'}</span>
      <span class="ft">${m.n_assisted && m.assist_overlap_rate != null ? `겹침 ${(m.assist_overlap_rate * 100).toFixed(0)}%` : ''}</span></td>`;
    if (!ref) return `<tr><td class="name">${esc(LBL(r))}</td>${dash(5)}${assist}${ov}${dash(1)}</tr>`;
    const B = M(ref.r), bl = (B.truck_wait_by_type || {}).LD || {}, xl = (m.truck_wait_by_type || {}).LD || {};
    const scB = (B.busy_time_per_crane || {}).SC, scR = (m.busy_time_per_crane || {}).SC, lcB = (B.busy_time_per_crane || {}).LC, lcR = (m.busy_time_per_crane || {}).LC;
    return `<tr><td class="name">${esc(LBL(r))}<span class="ft">${esc(ref.name)}</span></td>
      ${cell(B.truck_wait_sum, m.truck_wait_sum)}${cell(ref.r.makespan, r.makespan)}${cell(B.truck_wait_internal, m.truck_wait_internal)}${cell(B.truck_wait_external, m.truck_wait_external)}
      ${bl.n ? cell(bl.sum, xl.sum) : '<td class="num muted">적하 없음</td>'}${assist}${ov}
      <td class="num"><span class="v" style="font-size:13.5px">${fmt(scR)} / ${fmt(lcR)}</span><span class="ft">SC ${fmt(scB)} → ${fmt(scR)} · LC ${fmt(lcB)} → ${fmt(lcR)}</span></td></tr>`;
  }).join('');
  const rolls = rs.filter(r => M(r).rolling && r.makespan != null).map(r => {
    const m = M(r), v = m.vs_actual_pct;
    const head = BASE(r) === 'rolling_baseline' && v != null
      ? `<div class="msg ${Math.abs(v) <= 15 ? 'ok' : 'warn'}" style="margin-top:10px">현재 운영 재현: 실제 기록 대비 Σ 트럭 대기 <b>${(v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v).toFixed(1)}%</b> (0 에 가까울수록 현재 운영을 잘 재현)</div>` : '';
    return `<details class="rolldet fold"><summary>${esc(LBL(r))} <span class="note">정보 · 작업 투입 · 재계획</span></summary><div>${head}${rollingCards(r, rs)}</div></details>`;
  }).join('');
  return `<div class="tblwrap"><table class="tbl gain"><thead><tr>
      <th>모델</th><th class="num">Σ 트럭 대기</th><th class="num">makespan</th><th class="num">AGV 대기</th><th class="num">외부트럭 대기</th>
      <th class="num">적하(LD) 대기</th><th class="num" title="반대편 크레인이 대신한 rehandle / 전체">지원 rehandle</th>
      <th class="num" title="지원 rehandle 동안 원래 크레인이 다른 작업을 한 시간 / rehandle 끝나기를 기다린 시간">겹침 / 기다림 (s)</th>
      <th class="num" title="크레인별 작업 시간 합">작업 시간 SC / LC</th></tr></thead><tbody>${rows}</tbody></table></div>${rolls}`;
}
function gainHTML(rs) {
  const groups = bkGroups(rs);
  const head = `<div class="hint" style="margin:0 0 10px">− 는 줄어듦 (초록 = 좋아짐). 아래 작은 줄은 기준 → 이 모델 값입니다.</div>`;
  if (groups.length < 2 && !(groups[0] && groups[0].v)) return head + gainGroupHTML(rs);
  return head + groups.map(g => `<div class="sect"><div class="sect-h">${esc(g.label)} <span class="note">${esc(BK_NOTE[g.v] || '')}</span></div>${gainGroupHTML(g.rs)}</div>`).join('');
}

// ---------------------------------------------------------------- 노트북 그림 · 상세 · 로그
function figureSources(r, ctx) {
  const live = (ctx.figures || {})[r.method];
  if (live && live.length) return live.map(b => 'data:image/png;base64,' + b);
  const n = (ctx.figureCounts || {})[r.method] || 0;
  return Array.from({length: n}, (_, i) => `/api/runs/${ctx.runId}/figure?method=${encodeURIComponent(r.method)}&i=${i}`);
}
function figuresHTML(rs, ctx) {
  const withFigs = rs.filter(r => figureSources(r, ctx).length);
  if (!withFigs.length) return '<div class="empty">노트북 그림이 없습니다. 모델 옵션의 \'노트북 원본 차트 그리기\' 를 켜고 실행하면 여기에 나옵니다.</div>';
  const figs = r => figureSources(r, ctx).map(s => `<div class="figwrap"><img src="${s}" alt="${esc(r.label)} 노트북 그림"></div>
    <div class="small" style="margin:4px 0 10px"><a href="${s}" target="_blank">새 창에서 원본 크기로</a></div>`).join('');
  if (UI.figCmp && withFigs.length > 1) {
    const idx = k => { const i = withFigs.findIndex(r => r.method === k); return i < 0 ? 0 : i; };
    const L = idx(UI.figL), R = UI.figR ? idx(UI.figR) : Math.min(1, withFigs.length - 1);
    const sel = (side, i) => `<select data-figside="${side}">${withFigs.map((r, j) => `<option value="${esc(r.method)}"${j === i ? ' selected' : ''}>${esc(r.label)}</option>`).join('')}</select>`;
    return `<div class="row" style="margin-bottom:10px"><button class="btn sm" data-figcmp>하나씩 보기</button></div>
      <div class="figcmp">${[['L', L], ['R', R]].map(([s, i]) => `<div>${sel(s, i)}<div style="margin-top:8px">${figs(withFigs[i])}</div></div>`).join('')}</div>`;
  }
  const i = Math.min(UI.fig, withFigs.length - 1);
  return `<div class="detail-l"><div class="vlist">${withFigs.map((r, j) => `<button data-fig="${j}" class="${j === i ? 'on' : ''}">${esc(r.label)}</button>`).join('')}
      ${withFigs.length > 1 ? '<button data-figcmp style="margin-top:8px;color:var(--ink-3)">두 개 나란히 보기</button>' : ''}</div><div>${figs(withFigs[i])}</div></div>`;
}
function detailHTML(r, ctx) {
  if (!r) return '';
  const notes = (r.notes || []).map(n => `<div class="msg info small">${esc(n)}</div>`).join('');
  const err = r.error ? `<div class="msg err small"><b>메시지</b><pre style="white-space:pre-wrap;margin:6px 0 0;font:12px/1.5 var(--mono)">${esc(r.error)}</pre></div>` : '';
  const byTask = {}; (r.schedule || []).forEach(e => byTask[e.task] = e);
  const seq = Object.entries(r.crane_sequences || {}).map(([c, ts]) =>
    `<div class="seqline"><b style="color:${CRANE_COLOR[c] || 'inherit'}">${esc(c)}</b> → ${ts.map(t => { const e = byTask[t] || {};
      return `<span class="${e.kind === 'RH' ? (e.assisted ? 'tk as' : 'tk rh') : 'tk'}">${esc(t)}</span>`; }).join(' → ')}</div>`).join('');
  const rows = (r.schedule || []).map(e => `<tr><td>${esc(e.crane)}</td><td class="num">${e.seq}</td><td>${esc(e.task)}</td>
      <td>${e.kind === 'RH' ? (e.assisted ? typeChip('AS') : typeChip('RH')) : typeChip(e.job_type)}</td>
      <td class="num">${e.o}</td><td class="num">${e.d}</td><td class="num">${fmt(e.start)}</td><td class="num">${fmt(e.end)}</td>
      <td class="num">${fmt(e.duration)}</td><td class="num">${e.rh_time ? fmt(e.rh_time) : ''}</td>
      <td class="num">${e.kind === 'main' ? fmt(e.ready) : ''}</td><td class="num">${e.kind === 'main' ? fmt(e.truck_out - e.ready) : ''}</td></tr>`).join('');
  const log = (ctx.logs || {})[r.method];
  const logHTML = log !== undefined ? `<pre class="log">${esc(log || '(로그 없음)')}</pre>`
    : (ctx.runId ? `<button class="btn sm" data-fetchlog="${esc(r.method)}">저장된 솔버 로그 불러오기</button><pre class="log" data-logout style="margin-top:8px;display:none"></pre>` : '');
  return `${notes}${err}
    ${seq ? `<div class="sect"><div class="sect-h">크레인별 순서 <span class="note">보라 = 반대편 크레인이 대신한 rehandle · 회색 = 원래 크레인의 rehandle</span></div>${seq}</div>` : ''}
    ${rows ? `<div class="sect"><div class="sect-h">스케줄</div><div class="scroll"><table class="tbl"><thead><tr><th>크레인</th><th class="num">#</th><th>작업</th><th>유형</th><th class="num">o</th><th class="num">d</th>
      <th class="num">시작</th><th class="num">끝</th><th class="num">길이</th><th class="num">포함 RH</th><th class="num">트럭 도착</th><th class="num">트럭 대기</th></tr></thead><tbody>${rows}</tbody></table></div></div>` : ''}
    <div class="sect"><div class="sect-h">솔버 로그</div>${logHTML}</div>`;
}

// ---------------------------------------------------------------- 붙이기
export function resetResultUI() { UI.tab = 'cmp'; UI.det = 0; UI.fig = 0; }
export function mountResults(host, ctx) {
  const rs = ctx.results || [];
  if (!rs.length) { host.innerHTML = ctx.emptyHTML || '<div class="empty">아직 끝난 모델이 없습니다.</div>'; return; }
  const act = ctx.actual;
  const nFig = rs.filter(r => figureSources(r, ctx).length).length;
  const tabBody = {
    cmp: () => { const groups = bkGroups(rs), g = groups.find(x => x.v === UI.mv) || groups[0];
      const seg = groups.length > 1 ? `<div class="seg sm" role="tablist">${groups.map(x => `<button data-mv="${esc(x.v)}" class="${x === g ? 'on' : ''}">${esc(x.label)}</button>`).join('')}</div>` : '';
      const wb = waitBarsHTML(g.rs);
      return `<div class="sect"><div class="sect-h">지표별 비교 ${seg}<span class="note">${esc(BK_NOTE[g.v] || '같은 인스턴스를 모델별로')}</span></div>${metricTableHTML(g.rs, act)}</div>
        ${wb ? `<div class="sect"><div class="sect-h">Σ 트럭 대기가 어느 작업에서 생겼나 <span class="note">${esc(g.label)}</span></div>${wb}</div>` : ''}
        ${bkPairHTML(rs, act)}
        <details class="fold"><summary>솔버 지표까지 한 표로 <span class="note">목적값 · bound · gap · 변수 · 제약 · MIP 대비</span></summary><div style="margin-top:10px">${compareTableHTML(rs, act)}</div></details>`; },
    gain: () => gainHTML(rs),
    play: () => replayHTML(rs),
    gantt: () => ganttStack(bkInterleave(rs)),
    fig: () => figuresHTML(rs, ctx),
    det: () => { const i = Math.min(UI.det, rs.length - 1);
      return `<div class="detail-l"><div class="vlist">${rs.map((r, j) => `<button data-det="${j}" class="${j === i ? 'on' : ''}">${esc(r.label)}</button>`).join('')}</div>
        <div>${detailHTML(rs[i], ctx)}</div></div>`; },
  };
  const scrollY = window.scrollY;
  const con = conclusion(rs);
  host.innerHTML = `<div class="panel"><div class="panel-h concl"><div><h2>${esc(con.title)}</h2>${con.sub ? `<div class="concl-sub">${esc(con.sub)}</div>` : ''}</div>
        <span class="note">${esc(ctx.objectiveLabel || '')}</span></div>
      <div class="tblwrap">${headlineHTML(rs, act)}</div>${caveatsHTML(rs, act)}</div>
    <div class="rtabs"><div class="tabs" role="tablist">${TABS.map(([k, t]) => `<button role="tab" data-rtab="${k}" class="${UI.tab === k ? 'on' : ''}" aria-selected="${UI.tab === k}">${t}${k === 'fig' && nFig ? `<span class="cnt">${nFig}</span>` : ''}</button>`).join('')}</div>
      <div class="rtab">${tabBody[UI.tab]()}</div></div>`;
  window.scrollTo(0, scrollY);
  const again = () => mountResults(host, ctx);
  $$('[data-rtab]', host).forEach(b => b.onclick = () => { UI.tab = b.dataset.rtab; again(); });
  $$('[data-det]', host).forEach(b => b.onclick = () => { UI.det = +b.dataset.det; again(); });
  $$('[data-mv]', host).forEach(b => b.onclick = () => { UI.mv = b.dataset.mv; again(); });
  if (UI.tab === 'play') bindReplay(host, rs, ctx.instance, again);
  $$('[data-fig]', host).forEach(b => b.onclick = () => { UI.fig = +b.dataset.fig; again(); });
  $$('[data-figcmp]', host).forEach(b => b.onclick = () => { UI.figCmp = !UI.figCmp; again(); });
  $$('[data-figside]', host).forEach(s => s.onchange = () => { UI[s.dataset.figside === 'L' ? 'figL' : 'figR'] = s.value; again(); });
  $$('[data-fetchlog]', host).forEach(b => b.onclick = async () => {
    const out = $('[data-logout]', host); out.style.display = ''; out.textContent = '불러오는 중…';
    out.textContent = await api(`/api/runs/${ctx.runId}/log?method=${encodeURIComponent(b.dataset.fetchlog)}`) || '(로그 없음)';
  });
}
