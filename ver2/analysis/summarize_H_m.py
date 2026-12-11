"""H (0 · 5 · 10 · 20 · 30분) 과 추월 상한 m (1 · 2 · 3) 의 효과. 기준 = 협업 없음 · 순서 고정 (H 0분)."""
import csv, collections
def load(f):
    R = list(csv.DictReader(open(f, encoding='utf8')))
    for r in R:
        for k in ('makespan', 'truck_wait', 'H', 'time_total', 'empty_travel'): r[k] = float(r[k] or 0)
        for k in ('assist', 'n_swaps', 'n_assist', 'max_overtaken'): r[k] = int(float(r[k] or 0))
    return R
A = load('results/syn1h_main.csv') + load('results/syn1h_H0.csv')
M = load('results/syn1h_m.csv')
for name, R in (('H0', load('results/syn1h_H0.csv')), ('m', M)):
    print(name, len(R), dict(collections.Counter(r['status'][:10] for r in R)), 'lex', dict(collections.Counter(r['lex_status'] for r in R)), '검증 표시', sum(1 for r in R if r['verify'] != 'ok'),
          '시간 합 %.0f초 최대 %.0f' % (sum(r['time_total'] for r in R), max(r['time_total'] for r in R)))
ids = sorted({r['id'] for r in A})
get = {(r['id'], r['assist'], r['rule'], r['H']): r for r in A}
base = {i: get[i, 0, 'fixed', 0.0]['makespan'] for i in ids}
HS = (0.0, 300.0, 600.0, 1200.0, 1800.0)
CF = [(0, 'fixed', '협업 없음 · 고정'), (0, 'type', '조정(유형)'), (1, 'fixed', '협업'), (1, 'adjacent', '협업+이웃'), (1, 'type', '협업+유형')]
def table(sel, title):
    print('\n' + title + '  (H 0분 기준 대비 makespan 감소 %, 괄호 = 지원한 리핸들 수 평균)')
    print('  %-16s' % '' + ''.join('%14s' % ('H %d분' % (h / 60)) for h in HS))
    for a, rule, nm in CF:
        row = ''
        for h in HS:
            rs = [get[i, a, rule, h] for i in sel]
            row += '%8.2f (%3.1f)' % (100 * sum(1 - r['makespan'] / base[r['id']] for r in rs) / len(rs), sum(r['n_assist'] for r in rs) / len(rs))
        print('  %-16s' % nm + row)
meta = {r['id']: (r['scenario'], r['rh_level']) for r in A}
table(ids, '전체 40개')
for lv in ('real', 'ldhigh'): table([i for i in ids if meta[i][1] == lv], f'리핸들 {lv} 20개')
table([i for i in ids if meta[i] == ('sea', 'ldhigh')], '해측만 바쁨 · 적하 리핸들 많음 5개')
table([i for i in ids if meta[i] == ('busy', 'ldhigh')], '둘 다 바쁨 · 적하 리핸들 많음 5개')
print('\nH 0 → 10분에서 makespan 이 달라진 인스턴스 수 (40개 중)')
for a, rule, nm in CF:
    print('  %-16s 0→5분 %d, 5→10분 %d, 10→30분 %d' % (nm, *[sum(1 for i in ids if get[i, a, rule, h1]['makespan'] < get[i, a, rule, h0]['makespan'] - 0.05) for h0, h1 in ((0.0, 300.0), (300.0, 600.0), (600.0, 1800.0))]))
print('\n추월 상한 m (유형 기준, H 20분): 기준 대비 makespan 감소 %, 바꾼 쌍, 실제 최대 추월')
bm = {i: get[i, 0, 'fixed', 1200.0]['makespan'] for i in ids}
for a in (0, 1):
    for m in ('1', '2', '3'):
        rs = [r for r in M if r['assist'] == a and r['m'] == m]
        print('  %s m=%s: %.2f%%, 바꾼 쌍 %.2f, 최대 추월 %d, 대기 합 %.0f초, 가장 오래 기다린 차량 평균 %.0f초 (n=%d)' % ('협업 ' if a else '협업 없음', m, 100 * sum(1 - r['makespan'] / bm[r['id']] for r in rs) / len(rs),
              sum(r['n_swaps'] for r in rs) / len(rs), max(r['max_overtaken'] for r in rs), sum(r['truck_wait'] for r in rs) / len(rs), sum(float(r['truck_wait_max']) for r in rs) / len(rs), len(rs)))
    d = [sum(1 for i in ids if next(r for r in M if r['id'] == i and r['assist'] == a and r['m'] == m1)['makespan'] < next(r for r in M if r['id'] == i and r['assist'] == a and r['m'] == m0)['makespan'] - 0.05) for m0, m1 in (('1', '2'), ('2', '3'))]
    print('    m 을 늘려 더 줄어든 인스턴스: 1→2 %d개, 2→3 %d개' % tuple(d))
# 주 실험과 m 실험의 같은 설정(m=2, H 20분) 값 비교: 코드 수정 전후 일치 확인
diff = [(i, a, get[i, a, 'type', 1200.0]['makespan'], next(r for r in M if r['id'] == i and r['assist'] == a and r['m'] == '2')['makespan']) for i in ids for a in (0, 1)]
print('\n같은 설정을 두 번 푼 80건의 makespan 차이: 최대 %.3f초, 0.05초 넘는 것 %d건' % (max(abs(x[2] - x[3]) for x in diff), sum(1 for x in diff if abs(x[2] - x[3]) > 0.05)))
