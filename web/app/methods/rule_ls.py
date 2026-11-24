"""
규칙 기반 지역탐색 (RBLS) — 수리모형의 결정에서 나온 규칙으로 고르는 휴리스틱 (2026-11-09)
================================================================================

협업 MIP · 보완 ver 의 결정을 그대로 탐색 대상으로 삼는다.

  x_rv  rehandle 을 누가 하나          → 이동 ASSIST (원래 → 반대편) · UNASSIST (반대편 → 원래)
  y_ij  반대편 크레인 순서의 어느 자리  → ASSIST 의 자리 후보 (빈틈 · 시각 창 [a_r, s_j) 안)
  w_ij  본 작업 순서 교환 (보완 ver)   → 이동 SWAP (이웃한 두 본 작업, 원래 거리 ≤ K, 고정 유형 · 잠금 제외)
  z_ij  크레인 간섭 순서               → 디코더가 정함 (간섭하는 머리 작업은 두 경우를 끝까지 계산해 고름, rollout)
  s_i   시작 시각                      → 디코더가 계산 (목록이 정해지면 가장 이른 시작이 최선, 성질 P1)

표현: 크레인마다 작업 목록 (본 작업 + 그 크레인이 하는 rehandle).
  - 원래 크레인의 rehandle 은 그 본 작업 바로 앞에 붙어 다닌다 (11′ HOME_RH_FIXED 를 목록 모양으로 만족)
  - 반대편 크레인은 위 rehandle 부터 차례로 맡는다 (r1, r2, … 앞부분, 성질 P5 접두 규칙)

한 번 반복:
  1. 현재 스케줄에서 후보 이동마다 점수 = 이득 − 비용 을 O(n) 로 어림한다 (지연 전파 공식, 성질 P2)
       이득 = 당겨지는 시간 × 그 뒤로 이어지는 '크레인 때문에 기다리는' 트럭 수
       비용 = 밀리는 시간에서 빈틈을 뺀 만큼 × 그 뒤로 이어지는 트럭 수
     지배 규칙: 본 작업이 자기 트럭 도착에 묶여 있으면(대기열 없음) 지원 이득 0 → 후보에서 뺌 (규칙 R1)
  2. 점수 상위 M 개만 디코더로 정확히 계산, 가장 좋은 개선을 적용
  3. 개선이 없으면 지역 최적 → 무작위로 몇 수 흔들고(ILS) 다시 1 부터, 가장 좋은 해를 기억

최종 해는 rules.verify 로 노트북 제약(보완 ver 면 교환 규칙 포함)을 다시 검사한다.
"""

from __future__ import annotations

import contextlib
import io
import random
import time
from collections import Counter

from ..schema import validate
from .. import nbrunner
from .base import Method, ScheduleEntry
from .rules import EPS, tasks_of, verify, objective, first_start
from .window_rule import decode


OTHER = {"SC": "LC", "LC": "SC"}


class _Search:
    """한 인스턴스에 대한 탐색 상태 · 점수 계산."""

    def __init__(self, inst, tasks, prec, name, rollout, swap_cfg, allow_assist, assist_types, max_slots):
        self.inst, self.tasks, self.prec, self.name = inst, tasks, prec, name
        self.p = inst.params
        self.rollout = rollout
        self.swap = swap_cfg                       # None 또는 {"K": int, "fixed": tuple, "locked": set}
        self.allow_assist = allow_assist
        self.assist_types = assist_types           # {"GO", "LD"} 중 지원을 허용할 본 작업 유형
        self.max_slots = max_slots
        self.rids = {}                             # 본 작업 → [r1, r2, …]
        for t, q in tasks.items():
            if q.type == "RH":
                self.rids.setdefault(q.parent, []).append(t)
        for j in self.rids:
            self.rids[j].sort(key=lambda r: int(r.rsplit("_r", 1)[1]))
        self.pi = {}
        for c, jobs in (("SC", inst.seq_sc), ("LC", inst.seq_lc)):
            for k, j in enumerate(jobs):
                self.pi[j.id] = k
        w = {}
        for t, q in tasks.items():
            if q.type == "RH":
                w[t] = 0.0
            elif name == "go_wait":
                w[t] = 1.0 if q.type == "GO" else 0.0
            else:
                w[t] = 1.0                         # truck_wait (makespan 도 점수는 트럭 대기로 어림)
        self.w = w
        self.cache = {}
        self.evals = 0
        self.tie = 0.0
        self.deadline = None

    # ---------------- 평가 ----------------
    def travel(self, a, b):
        return abs(self.tasks[a].d - self.tasks[b].o) * self.p.t_hat

    def evaluate(self, seqs):
        key = (tuple(seqs["SC"]), tuple(seqs["LC"]))
        if key in self.cache:
            return self.cache[key]
        self.evals += 1
        st = decode(self.inst, self.tasks, seqs, self.prec, self.name, self.rollout, self.deadline)
        if st is None:
            out = (None, None)
        else:
            v = objective(self.inst, self.tasks, st, self.name)
            if self.tie:
                # 동점이면 모든 작업을 일찍 끝내는 쪽 (롤링에서 다음 정보에 대비, 성질 P8)
                v += self.tie * sum(st[t] + q.duration for t, q in self.tasks.items())
            out = (v, st)
        self.cache[key] = out
        return out

    # ---------------- 현재 해 분석 ----------------
    def analyse(self, seqs, starts):
        tasks = self.tasks
        self.seqs, self.starts = seqs, starts
        self.end = {t: starts[t] + tasks[t].duration for t in tasks}
        self.pos = {t: (c, k) for c, seq in seqs.items() for k, t in enumerate(seq)}
        # 크레인 c 의 k 번째 작업 앞 빈 시간 (앞 작업 끝 + 이동 이후 기다린 시간)
        self.slack = {}
        for c, seq in seqs.items():
            for k, t in enumerate(seq):
                bound = (self.end[seq[k - 1]] + self.travel(seq[k - 1], t)) if k else first_start(self.inst, c, tasks[t].o)
                self.slack[t] = starts[t] - bound
        # 자기 하한: 트럭 도착 · 상대 크레인에 있는 선행 작업 끝 (같은 크레인 사슬은 함께 움직이므로 뺀다)
        preds = {t: [] for t in tasks}
        for a, b in self.prec:
            preds[b].append(a)
        self.preds = preds
        self.own_lb = {t: max([tasks[t].ready] + [self.end[a] for a in preds[t] if self.pos[a][0] != self.pos[t][0]])
                       for t in tasks}

    def pull_gain(self, c, k, delta):
        """c 의 k 번째 작업을 delta 만큼 당길 수 있을 때 줄어드는 (가중) 대기 — 앞 작업에 묶인 동안만 이어진다."""
        seq, g, d = self.seqs[c], 0.0, delta
        for idx in range(k, len(seq)):
            t = seq[idx]
            if idx > k:
                if self.slack[t] > EPS:
                    break
                d = min(d, self.starts[t] - self.own_lb[t])
            if d <= EPS:
                break
            g += self.w[t] * d
        return g

    def push_cost(self, c, k, delta):
        """c 의 k 번째 작업이 delta 만큼 밀릴 때 늘어나는 (가중) 대기 — 뒤 작업의 빈 시간이 흡수한다."""
        seq, cost, d = self.seqs[c], 0.0, delta
        for idx in range(k, len(seq)):
            t = seq[idx]
            if idx > k:
                d = max(0.0, d - max(0.0, self.slack[t]))
            if d <= EPS:
                break
            cost += self.w[t] * d
        return cost

    # ---------------- 후보 이동 ----------------
    def home_rhs(self, j):
        c = self.tasks[j].home
        return [r for r in self.rids.get(j, ()) if self.pos[r][0] == c]

    def helper_rhs(self, j):
        c = self.tasks[j].home
        return [r for r in self.rids.get(j, ()) if self.pos[r][0] != c]

    def candidates(self):
        out = []
        if self.allow_assist:
            out += self._assist_moves()
            out += self._unassist_moves()
        if self.swap is not None and self.swap["K"] > 0:
            out += self._swap_moves()
        return out

    def _assist_moves(self):
        tasks, st, out = self.tasks, self.starts, []
        for j, rl in self.rids.items():
            q = tasks[j]
            if q.type not in self.assist_types:
                continue
            home_r = self.home_rhs(j)
            if not home_r:
                continue
            # 규칙 R1: j 가 자기 트럭 도착에 묶여 있으면 (대기열 없음) 지원해도 j 는 안 빨라짐
            if st[j] <= q.ready + EPS:
                continue
            h, g = q.home, OTHER[q.home]
            r = home_r[0]                                   # 접두 규칙: 위 rehandle 부터
            ch, kr = self.pos[r]
            seqh = self.seqs[h]
            u = seqh[kr - 1] if kr else None
            v = seqh[kr + 1]                               # 다음 rehandle 또는 j 자신
            u_end = (self.end[u] + self.travel(u, v)) if u else first_start(self.inst, h, tasks[v].o)
            prev_r = rl[rl.index(r) - 1] if rl.index(r) else None   # 반대편이 맡은 바로 위 rehandle
            seqg = self.seqs[g]
            k_min = (self.pos[prev_r][1] + 1) if prev_r else 0
            slots = []
            for k in range(k_min, len(seqg) + 1):
                up = seqg[k - 1] if k else None
                e_up = (self.end[up] + self.travel(up, r)) if up else first_start(self.inst, g, tasks[r].o)
                r_st = max(tasks[r].ready, e_up, self.end[prev_r] if prev_r else 0.0)
                if r_st >= st[j] - EPS:                    # j 가 시작한 뒤에는 소용없음
                    break
                r_end = r_st + tasks[r].duration
                # 이득: 원래 크레인 사슬에서 r 이 빠지고, v 는 (r 끝 · 원래 크레인 이동) 중 늦은 때부터
                new_v = max(u_end, r_end, tasks[v].ready)
                gain = self.pull_gain(h, kr + 1, st[v] - new_v) if st[v] - new_v > EPS else 0.0
                # 비용: 반대편 크레인 k 자리 다음 작업이 밀리는 만큼
                if k < len(seqg):
                    vp = seqg[k]
                    delay = max(0.0, r_end + self.travel(r, vp) - st[vp])
                    cost = self.push_cost(g, k, delay) if delay > EPS else 0.0
                else:
                    cost = 0.0
                slots.append((gain - cost, k))
            slots.sort(key=lambda x: -x[0])
            for sc, k in slots[:self.max_slots]:
                out.append((sc, ("assist", j, r, k)))
        return out

    def _unassist_moves(self):
        tasks, st, out = self.tasks, self.starts, []
        for j in self.rids:
            hr = self.helper_rhs(j)
            if not hr:
                continue
            r = hr[-1]                                     # 접두 규칙: 맨 아래 지원분부터 되돌림
            g, kg = self.pos[r]
            h = tasks[j].home
            seqg, seqh = self.seqs[g], self.seqs[h]
            gain = 0.0
            if kg + 1 < len(seqg):
                up = seqg[kg - 1] if kg else None
                vp = seqg[kg + 1]
                e_up = (self.end[up] + self.travel(up, vp)) if up else first_start(self.inst, g, tasks[vp].o)
                d = st[vp] - max(e_up, tasks[vp].ready)
                gain = self.pull_gain(g, kg + 1, d) if d > EPS else 0.0
            # 원래 크레인: j 의 첫 원래 rehandle (없으면 j) 바로 앞에 넣음
            x = (self.home_rhs(j) or [j])[0]
            kx = self.pos[x][1]
            up = seqh[kx - 1] if kx else None
            e_up = (self.end[up] + self.travel(up, r)) if up else first_start(self.inst, h, tasks[r].o)
            r_st = max(tasks[r].ready, e_up)
            delay = max(0.0, r_st + tasks[r].duration + self.travel(r, x) - st[x])
            cost = self.push_cost(h, kx, delay) if delay > EPS else 0.0
            out.append((gain - cost, ("unassist", j, r, kx)))
        return out

    def swappable(self, a, b):
        """a 가 지금 b 바로 앞 본 작업일 때, 둘을 바꿔도 되나 (보완 ver 규칙)."""
        s, ta, tb = self.swap, self.tasks[a], self.tasks[b]
        if self.pi[a] > self.pi[b]:
            return True                                    # 이미 바뀐 쌍을 원래대로 되돌리기
        if self.pi[b] - self.pi[a] > s["K"]:
            return False
        if ta.type in s["fixed"] and tb.type in s["fixed"]:
            return False
        return a not in s["locked"] and b not in s["locked"]

    def _block(self, seq, k):
        """seq[k] 본 작업과 그 바로 앞에 붙은 원래 크레인 rehandle 들의 구간 [lo, k]."""
        j, lo = seq[k], k
        while lo > 0 and self.tasks[seq[lo - 1]].type == "RH" and self.tasks[seq[lo - 1]].parent == j:
            lo -= 1
        return lo

    def _swap_moves(self):
        """본 작업 b 를 (자기 rehandle 과 함께) 앞으로 1~K 칸 옮기기. 1칸 = 이웃 교환.
        지나치는 본 작업 x 마다 (x, b) 를 바꿔도 되는지 확인 (원래 거리 ≤ K, 고정 유형 · 잠금 제외).
        뒤로 옮기기는 다른 작업을 앞으로 옮기는 것과 같아 따로 두지 않는다."""
        tasks, out = self.tasks, []
        K = self.swap["K"]
        for c, seq in self.seqs.items():
            mains = [k for k, t in enumerate(seq) if tasks[t].type != "RH"]
            for ib in range(1, len(mains)):
                kb = mains[ib]
                b = seq[kb]
                lb = self._block(seq, kb)
                for step in range(1, K + 1):
                    ia = ib - step
                    if ia < 0:
                        break
                    a = seq[mains[ia]]
                    if not self.swappable(a, b):
                        break                              # 더 앞으로는 a 를 지나야 하므로 그만
                    la = self._block(seq, mains[ia])
                    new = seq[:la] + seq[lb:kb + 1] + seq[la:lb] + seq[kb + 1:]
                    out.append((self._swap_score(c, seq, new, la, kb), ("swap", c, a, b, new)))
        return out

    def _swap_score(self, c, old, new, lo, hi):
        """구간 [lo, hi] 를 이 크레인만 놓고 다시 계산해 본 어림 (상대 크레인 간섭은 무시)."""
        tasks, st = self.tasks, self.starts
        prev = old[lo - 1] if lo else None
        t_end = self.end[prev] if prev else None
        last = prev
        newst = {}
        for t in new[lo:hi + 1]:
            if last is None:
                bound = first_start(self.inst, c, tasks[t].o)
            else:
                bound = (t_end if last == prev else newst[last] + tasks[last].duration) + self.travel(last, t)
            lb = tasks[t].ready
            for a in self.preds[t]:
                lb = max(lb, newst[a] + tasks[a].duration if a in newst else self.end[a])
            newst[t] = max(bound, lb)
            last = t
        pick = self.p.pick
        out_t = lambda t, s: s + (pick if tasks[t].type in ("DS", "GI") else tasks[t].duration)
        score = sum(self.w[t] * (out_t(t, st[t]) - out_t(t, newst[t])) for t in newst)
        if hi + 1 < len(old):
            nx = old[hi + 1]
            arr = newst[last] + tasks[last].duration + self.travel(last, nx)
            if arr > st[nx] + EPS:
                score -= self.push_cost(c, hi + 1, arr - st[nx])
            elif self.slack[nx] <= EPS:
                d = st[nx] - max(arr, self.own_lb[nx])
                if d > EPS:
                    score += self.pull_gain(c, hi + 1, d)
        return score

    @staticmethod
    def apply(seqs, mv):
        kind = mv[0]
        s = {c: list(v) for c, v in seqs.items()}
        if kind == "assist":
            _, j, r, k = mv
            h = next(c for c, v in s.items() if r in v)
            g = OTHER[h]
            s[h].remove(r)
            s[g].insert(k, r)
        elif kind == "unassist":
            _, j, r, kx = mv
            g = next(c for c, v in s.items() if r in v)
            h = OTHER[g]
            s[g].remove(r)
            s[h].insert(kx, r)
        else:
            _, c, a, b, new = mv
            s[c] = list(new)
        return s


class RuleLocalSearch(Method):
    key = "rule_ls"
    label = "규칙 기반 지역탐색 (지원)"
    short = "규칙 LS"
    role = "heuristic"
    solver = "Python (solver-free)"
    swap = False
    paper = "수리모형 결정(x · y · w · z · s)에서 나온 규칙 + 지연 전파 점수 + 지역탐색 (model/heuristic_design.md)"
    description = ("협업 MIP 의 결정을 그대로 탐색: rehandle 을 반대편에 넘기기 · 되돌리기(x), 넘길 자리(y). "
                   "후보마다 '당겨지는 시간 × 뒤에 기다리는 트럭 수 − 밀리는 시간 × 트럭 수' 로 어림하고 "
                   "상위 몇 개만 정확히 계산해 가장 좋은 수를 둔다. 간섭 순서(z) · 시작 시각(s)은 디코더가 정함.")
    options = {
        "time_limit": {"type": "number", "default": 10, "label": "휴리스틱 제한 (s)"},
        "rh_after_arrival": {"type": "checkbox", "default": True,
                             "label": "rehandle 은 트럭 도착 뒤에만 시작 (RH_AFTER_ARRIVAL)"},
        "ld_known": {"type": "checkbox", "default": True,
                     "label": "적하(LD) rehandle 은 AGV 도착 H분 전부터 미리 가능 (LD_LOOKAHEAD, 기본 켬)"},
        "ld_lookahead_min": {"type": "number", "default": 60, "label": "H: AGV 도착을 미리 아는 시간 (분, 기본 60)"},
        "allow_assist": {"type": "checkbox", "default": True, "label": "반대편 크레인 지원 (x · y)"},
        "help_go": {"type": "checkbox", "default": True, "label": "반출(GO) rehandle 지원 (SC 가 LC 를 도움)"},
        "help_ld": {"type": "checkbox", "default": True, "label": "적하(LD) rehandle 지원 (LC 가 SC 를 도움)"},
        "candidates": {"type": "number", "default": 10, "label": "반복마다 정확히 계산할 후보 수 M"},
        "max_slots": {"type": "number", "default": 4, "label": "rehandle 하나당 넘길 자리 후보 수"},
        "ils_rounds": {"type": "number", "default": 30, "label": "지역 최적에서 흔들고 다시 찾기 횟수 (0 = 안 함, 시간 제한 안에서)"},
        "tie_early": {"type": "checkbox", "default": True,
                      "label": "목적값이 같으면 작업을 일찍 끝내는 해 (롤링 근시안 완화)"},
        "init_v2": {"type": "checkbox", "default": True,
                    "label": "Window–Slack v2 해도 시작점으로 (무지원과 v2 중 좋은 쪽에서 시작)"},
        "rollout": {"type": "checkbox", "default": True,
                    "label": "간섭 순서를 끝까지 계산해 보고 결정 (끄면 빠른 탐욕 디코더)"},
        "draw_notebook_figure": {"type": "checkbox", "default": True, "label": "노트북 원본 차트 그리기"},
    }

    def swap_config(self, options):
        return None

    def solve(self, inst, options, context=None):
        t0 = time.perf_counter()
        res = self._new_result()
        invalid = validate(inst)["errors"]
        if invalid:
            res.status, res.error = "ERROR", "; ".join(invalid)
            return res
        name = options.get("objective", "truck_wait")
        if name not in ("makespan", "truck_wait", "go_wait"):
            raise ValueError("invalid objective")
        from .coop import ld_lookahead_seconds
        rh_arr = bool(options.get("rh_after_arrival", True))
        ld_h = ld_lookahead_seconds(options)
        limit = max(.05, float(options.get("time_limit", 10) or 10))
        M = max(1, int(float(options.get("candidates", 10) or 10)))
        rounds = max(0, int(float(options.get("ils_rounds", 30) or 0)))
        allow = bool(options.get("allow_assist", True))
        types = {t for t, k in (("GO", "help_go"), ("LD", "help_ld")) if options.get(k, True)}
        swap_cfg = self.swap_config(options)
        tasks, seqs0, prec = tasks_of(inst, True, rh_arr, ld_h)
        S = _Search(inst, tasks, prec, name, bool(options.get("rollout", True)), swap_cfg, allow, types,
                    max(1, int(float(options.get("max_slots", 4) or 4))))
        S.deadline = t0 + limit * 1.5
        S.tie = float(options.get("tie_weight", 1e-7) or 0.0) if options.get("tie_early", True) else 0.0
        val0, st0 = S.evaluate(seqs0)
        if st0 is None:
            res.status, res.error = "ERROR", "무지원 초기 스케줄을 만들지 못했습니다."
            return res
        rng = random.Random(int(float(options.get("seed", 0) or 0)))
        moves = Counter()
        hist = []

        def timeout():
            return nbrunner.cancelled() or time.perf_counter() - t0 >= limit

        def local_search(seqs, val, st, tag):
            it = 0
            while not timeout():
                S.analyse(seqs, st)
                cands = sorted(S.candidates(), key=lambda x: -x[0])
                best = None
                for n_try, (sc, mv) in enumerate(cands[:3 * M]):
                    if timeout():
                        break
                    if n_try >= M and best is not None:
                        break                              # 상위 M 개 안에 개선이 있으면 그중 최선
                    s2 = S.apply(seqs, mv)
                    v2, st2 = S.evaluate(s2)
                    if v2 is not None and v2 < val - 1e-6 and (best is None or v2 < best[0]):
                        best = (v2, s2, st2, mv, sc)
                if best is None:
                    break
                val, seqs, st = best[0], best[1], best[2]
                moves[best[3][0]] += 1
                it += 1
                hist.append((tag, best[3][0], round(best[4], 1), round(val, 1)))
            return seqs, val, st, it

        starts_ = [("무지원", seqs0, val0, st0)]
        if allow and bool(options.get("init_v2", True)) and types:
            # 시작점 후보 2: Window–Slack v2 해 (같은 디코더 · 같은 조건). 두 시작점에서 각각 내려가 좋은 쪽을 고른다
            from .window_rule import WindowRuleV2
            o2 = {**options, "time_limit": max(.05, limit * .1), "draw_notebook_figure": False,
                  "help_go": "GO" in types, "help_ld": "LD" in types}
            with contextlib.redirect_stdout(io.StringIO()):
                r2 = WindowRuleV2().solve(inst, o2)
            if r2.feasible:
                s_v2 = {c: [e.task for e in sorted(r2.schedule, key=lambda e: (e.start, e.end)) if e.crane == c] for c in ("SC", "LC")}
                v_v2, st_v2 = S.evaluate(s_v2)
                if v_v2 is not None and s_v2 != seqs0:
                    starts_.append(("v2", s_v2, v_v2, st_v2))

        def descend(sq, v, st_, tag):
            if swap_cfg is not None and allow:
                # 1단계: 지원만 (협업 MIP 와 같은 공간) → 2단계: 교환까지. 1단계 해도 2단계 공간 안이라 나빠지지 않음
                S.swap = None
                sq, v, st_, _ = local_search(sq, v, st_, tag + "1")
                S.swap = swap_cfg
                sq, v, st_, _ = local_search(sq, v, st_, tag + "2")
            else:
                sq, v, st_, _ = local_search(sq, v, st_, tag)
            return sq, v, st_

        best, start_from, val_start = None, "무지원", val0
        for lab_, sq, v, st_ in sorted(starts_, key=lambda x: x[2]):       # 좋은 시작점부터
            if best is not None and timeout():
                break
            sq, v, st_ = descend(sq, v, st_, lab_)
            if best is None or v < best[0] - 1e-6:
                best, start_from, val_start = (v, sq, st_), lab_, starts_[[x[0] for x in starts_].index(lab_)][2]
        n_round = 0
        while n_round < rounds and not timeout():
            n_round += 1
            s2, st2, v2 = best[1], best[2], best[0]
            for _ in range(2):                              # 무작위 두 수로 흔들기 (한 수씩 다시 계산)
                S.analyse(s2, st2)
                pool = S.candidates()
                if not pool:
                    break
                s_try = S.apply(s2, rng.choice(pool)[1])
                v_try, st_try = S.evaluate(s_try)
                if v_try is not None:
                    s2, st2, v2 = s_try, st_try, v_try
            if s2 is best[1]:
                continue
            s3, v3, st3, _ = local_search(s2, v2, st2, f"ILS{n_round}")
            if v3 < best[0] - 1e-6:
                best = (v3, s3, st3)
        val, seqs, st = best

        val0 = objective(inst, tasks, starts_[0][3], name)                 # 동점 처리 항을 뺀 실제 목적값
        val_start = objective(inst, tasks, next(x[3] for x in starts_ if x[0] == start_from), name)
        verify_cfg = None if swap_cfg is None else {"fixed": tuple(swap_cfg["fixed"]), "window": swap_cfg["K"]}
        errors = verify(inst, tasks, seqs, prec, st, True, verify_cfg)
        res.wall_time = res.solve_time = time.perf_counter() - t0
        res.objective_name = name
        if errors:
            res.status, res.error = "ERROR", "; ".join(errors[:20])
            return res
        p = inst.params
        assigned = {t: c for c, s in seqs.items() for t in s}
        for t, q in tasks.items():
            s_ = st[t]
            res.schedule.append(ScheduleEntry(
                task=t, crane=assigned[t], o=q.o, d=q.d, start=s_, end=s_ + q.duration,
                duration=q.duration, kind="RH" if q.type == "RH" else "main",
                job_type=q.type, parent=q.parent, home=q.home, assisted=assigned[t] != q.home,
                ready=q.ready, truck_out=s_ + (p.pick if q.type in ("DS", "GI") else q.duration)))
        res.status = "CANCELLED" if nbrunner.cancelled() else "HEURISTIC"
        res.feasible = True
        res.objective = objective(inst, tasks, st, name)
        # 최종 순서에서 원래와 뒤바뀐 본 작업 쌍
        inv, inv_ld = 0, 0
        for c, jobs in (("SC", inst.seq_sc), ("LC", inst.seq_lc)):
            real = [t for t in seqs[c] if tasks[t].type != "RH"]
            for ia, ta in enumerate(real):
                for tb in real[ia + 1:]:
                    if S.pi[ta] > S.pi[tb]:
                        inv += 1
                        inv_ld += tasks[ta].type == "LD" and tasks[tb].type == "LD"
        res.metrics.update(
            n_rehandles=inst.num_rehandles(), constraint_verified=True,
            comparison_reference="coop_swap" if self.swap else "coop",
            rh_after_arrival=rh_arr, ld_lookahead=ld_h, home_rh_fixed=True,
            allow_assist=allow, no_help_objective=round(val0, 4), start_from=start_from, start_objective=round(val_start, 4),
            ls_moves=dict(moves), ls_iterations=sum(moves.values()), ils_rounds=n_round,
            candidate_evaluations=S.evals, n_swaps=inv, n_swaps_ld=inv_ld,
            **({"swap_window": swap_cfg["K"], "swap_fixed_types": list(swap_cfg["fixed"])} if swap_cfg else {}))
        lab = {"assist": "넘기기", "unassist": "되돌리기", "swap": "순서 교환"}
        res.notes.append(f"시작점 {start_from} {val_start:.1f} (무지원 {val0:.1f}) → {res.objective:.1f} (무지원 대비 {100 * (val0 - res.objective) / val0 if val0 else 0:.1f} % 감소). "
                         f"둔 수 {sum(moves.values())}개 (" + ", ".join(f"{lab[k]} {v}" for k, v in moves.items()) + f"), "
                         f"정확 계산 {S.evals}번, 흔들기 {n_round}번.")
        if swap_cfg:
            res.notes.append(f"순서 교환: 원래 순서로 {swap_cfg['K']}칸 안, 고정 = "
                             f"{'·'.join(swap_cfg['fixed']) or '없음'}. 최종 순서에서 뒤바뀐 쌍 {inv}개 (적하끼리 {inv_ld}개).")
        res.notes.append("점수 = 당겨지는 시간 × 뒤에 기다리는 트럭 수 − 밀리는 시간(빈틈 뺀) × 트럭 수 로 후보를 좁히고, "
                         "상위 후보만 디코더로 정확히 계산. 본 작업이 자기 트럭 도착에 묶여 있으면 지원 후보에서 뺌.")
        print(f"[{self.key}] {res.status} objective={res.objective:.4f} (무지원 {val0:.4f}) moves={dict(moves)} evals={S.evals}")
        return res.finalize(t_hat=float(p.t_hat))


class RuleLocalSearchSwap(RuleLocalSearch):
    key = "rule_ls_swap"
    label = "규칙 기반 지역탐색 (지원 + 순서 교환)"
    short = "규칙 LS+교환"
    swap = True
    description = ("규칙 기반 지역탐색에 보완 ver 의 본 작업 순서 교환(w)을 더함: 이웃한 두 본 작업을 바꾸는 수 "
                   "(원래 순서로 K칸 안, 고정 유형 · 잠금 제외). 지원을 끄면 교환만.")
    options = {
        **RuleLocalSearch.options,
        "swap_window": {"type": "number", "default": 2, "label": "순서 교환 범위 K (원래 순서로 몇 칸 안까지)"},
        "swap_fixed_ld": {"type": "checkbox", "default": False, "label": "적하끼리는 순서 고정 (기본 끔)"},
        "swap_fixed_ds": {"type": "checkbox", "default": False, "label": "양하끼리도 순서 고정"},
    }

    def swap_config(self, options):
        from .coop_swap import swap_fixed_types
        return {"K": max(0, int(float(options.get("swap_window", 2) or 0))),
                "fixed": swap_fixed_types(options),
                "locked": set(options.get("_swap_locked") or ())}
