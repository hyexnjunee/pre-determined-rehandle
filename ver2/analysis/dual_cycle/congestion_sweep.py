"""혼잡도에 따라 적하(LD) · 양하(DS) 섞기의 효과가 어떻게 달라지는지 본다.
(1) 실제 기록을 해측 크레인이 바쁜 정도로 나눠 기회를 센다.
(2) 차량 도착 시각을 theta 배로 당겨(theta=1 실제, 0=모두 와 있음) 혼잡을 만들고,
    유형 안 순서를 지키는 최적 merge 와 주어진 순서를 비교한다. 목적 둘: 종료 시각, 차량 대기 합.
해측 크레인 혼자 · 본 작업만 · 간섭 없음.
"""
import json, glob, csv, sys, collections
SRC = sys.argv[1] if len(sys.argv) > 1 else '../../from_ver1/01_inputs/instance_sets/exp2026_3h'
def dur(j, P): return ((j.get('r_c') or 0) * P['rh_inplace'] if j['type'] == 'LD' else 0) + P['pick_sc'] + P['t_hat'] * j['bay'] + P['drop_sc']
def sp(j): return j['bay'] if j['type'] == 'LD' else 0
def ep(j): return 0 if j['type'] == 'LD' else j['bay']
def step(t, pos, j, P, a):
    st = max(t + P['t_hat'] * abs(pos - sp(j)), a)          # 차량이 와 있어야 시작
    rh = (j.get('r_c') or 0) * P['rh_inplace'] if j['type'] == 'LD' else 0
    hand = st + P['pick_sc'] if j['type'] == 'DS' else st + dur(j, P)   # 차량이 떠나는 시각
    return st + dur(j, P), hand
def given(seq, P, pos0, A):
    t, pos, W = 0.0, pos0, 0.0
    for j in seq:
        t, h = step(t, pos, j, P, A[j['id']]); W += h - A[j['id']]; pos = ep(j)
    return t, W
def merge(LD, DS, P, pos0, A, oi, cap, obj):
    n, m = len(LD), len(DS)
    lab = {(0, 0, None): [(0.0, 0.0)]}
    for s in range(n + m):
        for i in range(max(0, s - m), min(n, s) + 1):
            j = s - i
            for last in ('LD', 'DS', None):
                cur = lab.get((i, j, last))
                if not cur: continue
                pos = pos0 if last is None else ep(LD[i - 1] if last == 'LD' else DS[j - 1])
                heads = ([LD[i]] if i < n else []) + ([DS[j]] if j < m else [])
                for job in heads:
                    if cap is not None:
                        if oi[job['id']] - s > cap: continue
                        if any(o is not job and s + 1 - oi[o['id']] > cap for o in heads): continue
                    key = (i + (job['type'] == 'LD'), j + (job['type'] == 'DS'), job['type'])
                    out = lab.setdefault(key, [])
                    for t, W in cur:
                        nt, h = step(t, pos, job, P, A[job['id']])
                        out.append((nt, W + h - A[job['id']]) if obj == 'W' else (nt, 0.0))
        for key in [k for k in lab if k[0] + k[1] == s + 1]:        # 비지배 label 만 남김
            L = sorted(set(lab[key])); keep = []; bw = float('inf')
            for t, W in L:
                if W < bw - 1e-9: keep.append((t, W)); bw = W
            lab[key] = keep
    fin = lab.get((n, m, 'LD'), []) + lab.get((n, m, 'DS'), [])
    return min(x[1] for x in fin) if obj == 'W' else min(x[0] for x in fin)

files = sorted(f for f in glob.glob(SRC + '/*.json') if 'index' not in f)
inst = []
for f in files:
    d = json.load(open(f, encoding='utf8'))
    seq = [j for j in d['seq_sc'] if j['type'] in ('LD', 'DS')]
    for j in seq: j['a'] = j.get('a') or 0.0
    inst.append((d, seq))

# (1) 실제 기록: 바쁜 정도별 기회
print('== (1) 실제 기록, 해측 크레인 가동률별 ==')
bins = [('가동률 < 0.6', 0, .6), ('0.6 ~ 0.8', .6, .8), ('0.8 이상', .8, 9)]
for lab_, lo, hi in bins:
    same = opp = n = 0; q2 = q2both = ends = 0
    for d, seq in inst:
        b = d['meta']['window_stats_3h']['sc_busy']
        if not (lo <= b < hi): continue
        n += 1; T = d['meta'].get('timing', {})
        for x in range(len(seq)):
            t = T.get(seq[x]['id'])
            if not t or t.get('c') is None: continue
            w = [k for k in seq[x + 1:] if k['a'] <= t['c']]; ends += 1
            if len(w) >= 2:
                q2 += 1; q2both += len({k['type'] for k in w}) == 2
            if x + 1 < len(seq) and seq[x]['type'] == seq[x + 1]['type']:
                same += 1
                k = next((y for y in seq[x + 2:] if y['type'] != seq[x]['type']), None)
                if k is not None and k['a'] <= t['c']: opp += 1
    print('%s: 구간 %d | 같은 유형 이어짐 %d, 그중 섞을 수 있던 곳 %d (%.1f%%) | 2대 이상 기다린 시점 %.1f%%, 그중 두 유형이 함께 %.1f%%' % (
        lab_, n, same, opp, 100 * opp / max(same, 1), 100 * q2 / max(ends, 1), 100 * q2both / max(q2, 1)))

# (2) 혼잡도 실험
print('\n== (2) 도착 시각을 theta 배로 당김 (두 유형이 다 있는 구간) ==')
rows = []
for th in (1.0, 0.75, 0.5, 0.25, 0.0):
    acc = collections.defaultdict(list)
    for d, seq in inst:
        LD = [j for j in seq if j['type'] == 'LD']; DS = [j for j in seq if j['type'] == 'DS']
        if not LD or not DS: continue
        P = d['params']; pos0 = d['block']['sc_init']; A = {j['id']: th * j['a'] for j in seq}; oi = {j['id']: x for x, j in enumerate(seq)}
        mk0, W0 = given(seq, P, pos0, A)
        r = dict(theta=th, wid=d['meta']['wid'], n=len(seq), mk_given=round(mk0), W_given=round(W0), wait_per_job=round(W0 / len(seq)))
        for cap, cl in ((1, 'k1'), (None, 'free')):
            mk = merge(LD, DS, P, pos0, A, oi, cap, 'mk'); W = merge(LD, DS, P, pos0, A, oi, cap, 'W')
            r['mk_' + cl] = round(mk); r['W_' + cl] = round(W)
            acc['mk_' + cl].append(1 - mk / mk0); acc['W_' + cl].append(1 - W / W0)
        acc['wpj'].append(W0 / len(seq)); rows.append(r)
    av = lambda k: 100 * sum(acc[k]) / len(acc[k])
    print('theta %.2f | 차량당 대기(주어진 순서) %4.0f초 | 종료 시각 감소: 이웃 1칸 %.2f%%, 유형 안 순서만 %.2f%% | 대기 합 감소: 이웃 1칸 %.2f%%, 유형 안 순서만 %.2f%% | 대기 줄어든 구간 %d/%d' % (
        th, sum(acc['wpj']) / len(acc['wpj']), av('mk_k1'), av('mk_free'), av('W_k1'), av('W_free'), sum(1 for x in acc['W_free'] if x > 0.005), len(acc['W_free'])))
with open('congestion_sweep.csv', 'w', newline='', encoding='utf8') as fp:
    w = csv.DictWriter(fp, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
