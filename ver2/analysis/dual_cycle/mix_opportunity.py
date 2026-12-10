"""해측 크레인(SC)의 적하(LD) · 양하(DS)를 섞을 기회가 얼마나 있는지 센다.
입력: exp2026_3h (63구간). 본 작업만 (BK · BTB 제외), SC 혼자, 간섭 없음.
규칙: 유형 안의 순서는 고정, 유형 사이의 순서만 조정.
"""
import json, glob, csv, sys, collections
SRC = sys.argv[1] if len(sys.argv) > 1 else '../../from_ver1/01_inputs/instance_sets/exp2026_3h'
rows = []; tot = collections.Counter()

def dur(j, P):
    rh = (j.get('r_c') or 0) * P['rh_inplace'] if j['type'] == 'LD' else 0
    return rh + P['pick_sc'] + P['t_hat'] * j['bay'] + P['drop_sc']
def start_pos(j): return j['bay'] if j['type'] == 'LD' else 0
def end_pos(j): return 0 if j['type'] == 'LD' else j['bay']

def simulate(order, P, pos0, t0):
    t, pos, empty = t0, pos0, 0.0
    for j in order:
        e = P['t_hat'] * abs(pos - start_pos(j)); empty += e
        t = max(t + e, j['a']) + dur(j, P); pos = end_pos(j)
    return t, empty

def best_merge(LD, DS, P, pos0, t0, orig_idx, cap):
    """유형 안 순서를 지키는 merge 중 종료 시각 최소 (동률이면 빈 주행 최소). cap = 원래 자리보다 앞당길 수 있는 칸 수 상한."""
    INF = (float('inf'), float('inf'))
    n, m = len(LD), len(DS)
    best = {(0, 0, None): (t0, 0.0)}
    for s in range(n + m):
        for i in range(max(0, s - m), min(n, s) + 1):
            j = s - i
            for last in ('LD', 'DS', None):
                cur = best.get((i, j, last))
                if cur is None: continue
                t, emp = cur
                pos = pos0 if last is None else end_pos(LD[i - 1] if last == 'LD' else DS[j - 1])
                for typ, lst, k in (('LD', LD, i), ('DS', DS, j)):
                    if k >= len(lst): continue
                    job = lst[k]
                    if cap is not None and orig_idx[job['id']] - s > cap: continue   # 너무 많이 앞당김
                    if cap is not None:
                        # 남은 작업 중 원래 자리가 s 보다 cap 넘게 뒤로 밀리는 것이 생기면 안 됨
                        nxt = [LD[i]] if i < n else []
                        nxt += [DS[j]] if j < m else []
                        if any(o['id'] != job['id'] and s + 1 - orig_idx[o['id']] > cap for o in nxt): continue
                    e = P['t_hat'] * abs(pos - start_pos(job))
                    nt = max(t + e, job['a']) + dur(job, P)
                    key = (i + (typ == 'LD'), j + (typ == 'DS'), typ)
                    val = (nt, emp + e)
                    if val < best.get(key, INF): best[key] = val
    return min(best.get((n, m, 'LD'), INF), best.get((n, m, 'DS'), INF))

files = sorted(f for f in glob.glob(SRC + '/*.json') if 'index' not in f)
for f in files:
    d = json.load(open(f, encoding='utf8')); P = d['params']; T = d['meta'].get('timing', {})
    seq = [j for j in d['seq_sc'] if j['type'] in ('LD', 'DS')]
    for j in seq: j['a'] = j.get('a') or 0.0
    LD = [j for j in seq if j['type'] == 'LD']; DS = [j for j in seq if j['type'] == 'DS']
    n = len(seq)
    trans = collections.Counter((a['type'], b['type']) for a, b in zip(seq, seq[1:]))
    same = trans[('LD', 'LD')] + trans[('DS', 'DS')]
    # 기회: 같은 유형이 이어지는 자리에서, 다른 유형의 다음 작업 차량이 이미 와 있었는가 (실제 기록 시각 기준)
    opp_c = opp_s = 0; jump = []
    for idx in range(n - 1):
        a, b = seq[idx], seq[idx + 1]
        if a['type'] != b['type']: continue
        k = next((x for x in range(idx + 2, n) if seq[x]['type'] != a['type']), None)
        if k is None: continue
        ta, tb = T.get(a['id']), T.get(b['id'])
        if not ta or not tb or ta.get('c') is None or tb.get('s') is None: continue
        if seq[k]['a'] <= ta['c']: opp_c += 1; jump.append(k - idx - 1)
        if seq[k]['a'] <= tb['s']: opp_s += 1
    pos0, t0 = d['block']['sc_init'], d['block'].get('sc_ready') or 0.0
    mk0, em0 = simulate(seq, P, pos0, t0)
    oi = {j['id']: x for x, j in enumerate(seq)}
    res = {}
    for cap in (1, 2, None):
        res[cap] = best_merge(LD, DS, P, pos0, t0, oi, cap) if LD and DS else (mk0, em0)
    work = sum(dur(j, P) for j in seq)
    r = dict(wid=d['meta']['wid'], group=d['meta']['group'], n=n, n_ld=len(LD), n_ds=len(DS),
             minor_share=round(min(len(LD), len(DS)) / n, 3) if n else 0,
             pairs=n - 1, same_pairs=same, ld_ld=trans[('LD', 'LD')], ds_ds=trans[('DS', 'DS')],
             opp_at_finish=opp_c, opp_at_next_start=opp_s, jump_median=(sorted(jump)[len(jump) // 2] if jump else ''),
             mk_given=round(mk0), empty_given=round(em0), work=round(work),
             mk_cap1=round(res[1][0]), empty_cap1=round(res[1][1]), mk_cap2=round(res[2][0]), empty_cap2=round(res[2][1]),
             mk_free=round(res[None][0]), empty_free=round(res[None][1]))
    rows.append(r)
with open('mix_opportunity.csv', 'w', newline='', encoding='utf8') as fp:
    w = csv.DictWriter(fp, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

def pct(a, b): return '%.1f%%' % (100 * a / b) if b else '-'
S = lambda k, rs=rows: sum(r[k] for r in rs)
print('구간', len(rows), '| SC 본 작업', S('n'), '| 적하', S('n_ld'), '양하', S('n_ds'))
print('한 유형만 있는 구간:', sum(1 for r in rows if min(r['n_ld'], r['n_ds']) == 0), '| 적은 쪽 비중 20% 미만:', sum(1 for r in rows if r['minor_share'] < .2))
print('이웃 쌍', S('pairs'), '| 같은 유형이 이어짐', S('same_pairs'), pct(S('same_pairs'), S('pairs')), '(적하-적하', S('ld_ld'), ', 양하-양하', S('ds_ds'), ')')
print('같은 유형이 이어진 자리 중, 앞 작업이 끝났을 때 다른 유형 차량이 이미 와 있던 경우:', S('opp_at_finish'), pct(S('opp_at_finish'), S('same_pairs')))
print('  뒤 작업을 시작할 때까지로 넓히면:', S('opp_at_next_start'), pct(S('opp_at_next_start'), S('same_pairs')))
print('기회가 하나라도 있는 구간:', sum(1 for r in rows if r['opp_at_finish'] > 0), '/', len(rows))
print('주어진 순서의 빈 주행 / (빈 주행 + 작업):', pct(S('empty_given'), S('empty_given') + S('work')))
for lab, mk, em in (('이웃 1칸', 'mk_cap1', 'empty_cap1'), ('2칸', 'mk_cap2', 'empty_cap2'), ('제한 없음', 'mk_free', 'empty_free')):
    imp = [r for r in rows if r[mk] < r['mk_given'] - 0.5]
    avg = sum(1 - r[mk] / r['mk_given'] for r in rows) / len(rows)
    print('[%s] 종료 시각이 줄어든 구간 %d/%d, 평균 감소 %.2f%%, 최대 %.2f%% | 빈 주행 합 %s → %s (%s)' % (
        lab, len(imp), len(rows), 100 * avg, 100 * max(1 - r[mk] / r['mk_given'] for r in rows), S('empty_given'), S(em), pct(S(em) - S('empty_given'), S('empty_given'))))
print('\n그룹별: 구간 | 같은 유형 이어짐 | 기회 | 종료 시각 감소(제한 없음, 평균)')
for g in sorted({r['group'] for r in rows}):
    rs = [r for r in rows if r['group'] == g]
    print(g, len(rs), '|', S('same_pairs', rs), '|', S('opp_at_finish', rs), pct(S('opp_at_finish', rs), S('same_pairs', rs)), '| %.2f%%' % (100 * sum(1 - r['mk_free'] / r['mk_given'] for r in rs) / len(rs)))
