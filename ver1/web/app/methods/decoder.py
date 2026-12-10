"""
디코더: 크레인별 작업 순서가 정해지면 시작 시각을 계산한다 (solver 없음)
=====================================================================

본 작업 순서 · rehandle 담당이 정해진 목록(seqs)을 받아, 노트북 제약(트럭 도착 · 이동 · 선행 · ETD 간섭)을
지키는 가장 이른 시작 시각을 계산한다. 규칙 기반 지역탐색(rule_ls)과 롤링의 '고정 순서 · 협업 없음'이 쓴다.

2026-11-26: window_rule.py(Window–Slack 규칙, 삭제)에 있던 것을 그대로 옮김. 계산 결과는 같다.
"""

from __future__ import annotations

import time

from .rules import EPS, objective, etd, conflict, first_start


# ----------------------------------------------------------------------
# 디코더: 고정된 크레인별 순서(seqs)에서 시작 시각을 계산한다.
# rules.decode 와 같은 직렬 생성(가장 빨리 시작할 수 있는 작업부터, 노트북 ETD 식)인데,
# 두 크레인의 머리 작업이 서로 간섭할 때 "누가 먼저 지나갈지"를 탐욕적으로 정하지 않고
# 두 경우를 끝까지 이어서 계산해 본 뒤(rollout) 목적값이 작은 쪽을 고른다.
# 탐욕 디코더만 쓰면 무지원 스케줄부터 MIP 보다 크게 나빠져서(실험 2026-10-13) 넣었다.
# ----------------------------------------------------------------------
def _setup(tasks, seqs, prec):
    assigned = {t: c for c, seq in seqs.items() for t in seq}
    preds = {t: set() for t in tasks}
    for seq in seqs.values():
        for a, b in zip(seq, seq[1:]):
            preds[b].add(a)
    for a, b in prec:
        preds[b].add(a)
    return assigned, preds


class _Ctx:
    """디코더가 반복해서 쓰는 값. 2026-10-28 속도 개선 (결과는 예전과 똑같음, 테스트로 확인):
    - 시작 가능 작업 = 각 크레인 순서의 맨 앞 작업뿐 (순서가 선행관계에 들어 있으므로)
    - 같은 크레인 제약은 바로 앞 작업만 보면 된다 (이동시간이 삼각부등식을 만족)
    - 상대 크레인 작업은 최근 것부터 보다가, 끝 + ETD 최댓값이 지금 하한보다 작아지면 멈춘다
      (한 크레인의 작업은 놓인 순서대로 끝나므로 그 앞 작업들은 하한을 올릴 수 없음)"""

    def __init__(self, inst, tasks, seqs, prec):
        self.inst, self.tasks, self.p = inst, tasks, inst.params
        self.assigned, self.preds = _setup(tasks, seqs, prec)
        self.seqs = {c: list(s) for c, s in seqs.items()}
        self.other = {"SC": "LC", "LC": "SC"}
        p = inst.params
        self.emax = (inst.block.n_bay + 1 + p.safety_margin + 1) * p.t_hat + 1e-9
        self.lb = {t: max(q.ready, first_start(inst, self.assigned[t], q.o)) for t, q in tasks.items()}

    def ready(self, starts, placed):
        out = []
        for c, seq in self.seqs.items():
            k = len(placed.get(c, ()))
            if k < len(seq):
                t = seq[k]
                if self.preds[t] <= starts.keys():
                    out.append(t)
        return out

    def earliest(self, starts, placed, tid):
        tasks, p = self.tasks, self.p
        t, c = tasks[tid], self.assigned[tid]
        st = self.lb[tid]
        mine = placed.get(c)
        if mine:
            q = tasks[mine[-1]]
            st = max(st, starts[mine[-1]] + q.duration + abs(q.d - t.o) * p.t_hat)
        for prev in self.preds[tid]:
            st = max(st, starts[prev] + tasks[prev].duration)
        oc = self.other.get(c)
        for prev in reversed(placed.get(oc, ())):
            q = tasks[prev]
            end = starts[prev] + q.duration
            if end + self.emax <= st:
                break
            if conflict(q, t, oc, p):
                st = max(st, end + etd(q, t, oc, p))
        return st

    def complete(self, starts, placed, n_done):
        """남은 작업을 가장 빨리 시작할 수 있는 순서로 채운다 (탐욕)."""
        starts = dict(starts)
        placed = {c: list(v) for c, v in placed.items()}
        n = len(self.tasks)
        while n_done < n:
            ready = self.ready(starts, placed)
            if not ready:
                return None
            e = {t: self.earliest(starts, placed, t) for t in ready}
            ch = min(ready, key=lambda t: (e[t], self.assigned[t] != "SC", t))
            starts[ch] = e[ch]
            placed.setdefault(self.assigned[ch], []).append(ch)
            n_done += 1
        return starts


def decode(inst, tasks, seqs, prec, name="truck_wait", rollout=True, deadline=None):
    cx = _Ctx(inst, tasks, seqs, prec)
    if not rollout:
        return cx.complete({}, {}, 0)
    p = inst.params
    starts, placed, done = {}, {}, 0
    while done < len(tasks):
        ready = cx.ready(starts, placed)
        if not ready:
            return None
        e = {t: cx.earliest(starts, placed, t) for t in ready}
        ch = min(ready, key=lambda t: (e[t], cx.assigned[t] != "SC", t))
        rivals = [t for t in ready if cx.assigned[t] != cx.assigned[ch]
                  and (conflict(tasks[ch], tasks[t], cx.assigned[ch], p) or conflict(tasks[t], tasks[ch], cx.assigned[t], p))]
        if rivals and (deadline is None or time.perf_counter() < deadline):
            best = None
            for c in [ch] + rivals:
                s2 = dict(starts); s2[c] = e[c]
                pl2 = {k: list(v) for k, v in placed.items()}
                pl2.setdefault(cx.assigned[c], []).append(c)
                full = cx.complete(s2, pl2, done + 1)
                if full is None:
                    continue
                v = objective(inst, tasks, full, name)
                if best is None or v < best[0] - EPS:
                    best = (v, c)
            if best:
                ch = best[1]
        starts[ch] = e[ch]
        placed.setdefault(cx.assigned[ch], []).append(ch)
        done += 1
    return starts
