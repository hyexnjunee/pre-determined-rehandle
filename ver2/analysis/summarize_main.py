"""results/syn1h_main.csv 요약: 기준(협업 없음 · 순서 고정, 같은 H) 대비 makespan · 차량 대기 변화."""
import csv, sys, collections
F = sys.argv[1] if len(sys.argv) > 1 else 'results/syn1h_main.csv'
R = list(csv.DictReader(open(F, encoding='utf8')))
for r in R:
    for k in ('makespan', 'truck_wait', 'H', 'makespan_sc', 'makespan_lc', 'empty_travel', 'time_total', 'gap'): r[k] = float(r[k] or 0)
    for k in ('assist', 'n_swaps', 'n_assist', 'n_rh', 'n_main', 'max_overtaken'): r[k] = int(float(r[k] or 0))
key = lambda r: (r['id'], r['H'])
base = {key(r): r for r in R if r['assist'] == 0 and r['rule'] == 'fixed'}
CFG = [(0, 'adjacent'), (0, 'type'), (1, 'fixed'), (1, 'adjacent'), (1, 'type')]
NAME = {(0, 'adjacent'): '조정(이웃)', (0, 'type'): '조정(유형)', (1, 'fixed'): '협업', (1, 'adjacent'): '협업+이웃', (1, 'type'): '협업+유형'}
def tab(rows, title):
    print('\n' + title); print('  %-12s %8s %8s %9s %8s %8s %8s' % ('', 'makespan', '줄어든', '대기 합', '바꾼 쌍', '지원', '빈 주행'))
    for c in CFG:
        rs = [r for r in rows if (r['assist'], r['rule']) == c]
        if not rs: continue
        d = [1 - r['makespan'] / base[key(r)]['makespan'] for r in rs]
        w = [1 - r['truck_wait'] / base[key(r)]['truck_wait'] for r in rs]
        e = [1 - r['empty_travel'] / base[key(r)]['empty_travel'] for r in rs]
        n = len(rs); av = lambda x: 100 * sum(x) / n
        print('  %-12s %7.2f%% %5d/%-3d %7.2f%% %8.2f %8.2f %7.2f%%' % (NAME[c], av(d), sum(1 for x in d if x > 1e-4), n, av(w), sum(r['n_swaps'] for r in rs) / n, sum(r['n_assist'] for r in rs) / n, av(e)))
H0 = 1200.0
tab([r for r in R if r['H'] == H0], '전체 40개 (H = 20분): 기준 대비 평균 감소')
for sc in ('calm', 'sea', 'land', 'busy'):
    tab([r for r in R if r['H'] == H0 and r['scenario'] == sc], f'혼잡도 {sc} (10개, H = 20분)')
for lv in ('real', 'ldhigh'):
    tab([r for r in R if r['H'] == H0 and r['rh_level'] == lv], f'리핸들 {lv} (20개, H = 20분)')
print('\nH 의 효과: 같은 설정에서 makespan 평균 (초)')
for lv in ('real', 'ldhigh'):
    print(' 리핸들', lv)
    for c in [(0, 'fixed')] + CFG:
        vals = []
        for H in (600.0, 1200.0, 1800.0):
            rs = [r for r in R if (r['assist'], r['rule']) == c and r['H'] == H and r['rh_level'] == lv]
            vals.append(sum(r['makespan'] for r in rs) / len(rs))
        diff = sum(1 for i in {r['id'] for r in R if r['rh_level'] == lv} if len({round(r['makespan'], 2) for r in R if r['id'] == i and (r['assist'], r['rule']) == c}) > 1)
        print('   %-12s 10분 %.1f · 20분 %.1f · 30분 %.1f | H 에 따라 값이 달라진 인스턴스 %d/20' % (NAME.get(c, '기준'), *vals, diff))
# 종료 시각을 어느 크레인이 정했나 · 마지막 도착이 정했나
import json, glob, os
last = {}
for f in glob.glob('data/syn1h/*.json'):
    if f.endswith('index.json'): continue
    d = json.load(open(f, encoding='utf8')); last[d['id']] = max(j['a'] for j in d['seq_sc'] + d['seq_lc'])
b = [r for r in R if r['assist'] == 0 and r['rule'] == 'fixed' and r['H'] == H0]
best = {}
for r in R:
    if r['H'] == H0: best[r['id']] = min(best.get(r['id'], 1e18), r['makespan'])
print('\n기준 해에서 종료 시각을 정한 크레인: 해측 %d · 육측 %d' % (sum(1 for r in b if r['makespan_sc'] >= r['makespan_lc']), sum(1 for r in b if r['makespan_sc'] < r['makespan_lc'])))
print('어떤 설정으로도 종료 시각이 줄지 않은 인스턴스: %d/40' % sum(1 for r in b if best[r['id']] > r['makespan'] - 1e-3), {sc: sum(1 for r in b if r['scenario'] == sc and best[r['id']] > r['makespan'] - 1e-3) for sc in ('calm', 'sea', 'land', 'busy')})
print('기준 makespan − 마지막 도착 (평균, 초):', {sc: round(sum(r['makespan'] - last[r['id']] for r in b if r['scenario'] == sc) / 10) for sc in ('calm', 'sea', 'land', 'busy')})
print('풀이: OPTIMAL %d/%d, 2단계 시간 제한 %d, 검증 표시 %d, 최대 추월 %d' % (sum(1 for r in R if r['status'] == 'OPTIMAL'), len(R), sum(1 for r in R if r['lex_status'] != 'OPTIMAL'), sum(1 for r in R if r['verify'] != 'ok'), max(r['max_overtaken'] for r in R)))
sw = collections.Counter()
for r in R:
    if r['H'] == H0 and r['rule'] == 'adjacent':
        for k, v in json.loads(r['swaps_by_type'] or '{}').items(): sw[k] += v
print('이웃 1칸 규칙에서 바꾼 쌍의 유형 (H 20분, 협업 유무 합):', dict(sw))
