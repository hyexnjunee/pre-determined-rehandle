"""
ver2 MIP — 순서가 주어진 트윈 야드 크레인 + 리핸들 협업 + 유형 기준 순서 조정
==============================================================================

ver1 의 `Reha_Crane_predetermined_swap.ipynb` 를 함수로 옮기고 아래를 바꿨다 (2026-12-10).

1. 순서 조정 규칙 `order_rule`
   - "fixed"    : 순서 고정 (ver1 의 SWAP_WINDOW = 0 과 같은 식)
   - "adjacent" : 원래 순서로 `window` 칸 안의 두 본 작업은 유형과 관계없이 바꿀 수 있음 (ver1 의 SWAP_WINDOW = window)
   - "type"     : **유형이 다른** 두 본 작업만 바꿀 수 있음 (적하 ↔ 양하, 반입 ↔ 반출). 같은 유형끼리는 원래 순서 고정.
                  `type_dist` 로 원래 거리 상한을 둘 수 있다 (None = 제한 없음)
2. 추월 상한 `overtake_max = m` : 한 본 작업을 앞지르는(원래는 뒤였는데 먼저 하는) 작업 수 ≤ m
3. 목적 : makespan 을 먼저 최소화하고, 그 값을 지키면서 (바꾼 쌍의 수 + 지원한 리핸들 수, 모든 작업의 시작 시각 합) 을 줄인다 (`lex = True`).
   → 종료 시각이 줄어들 때만 순서를 바꾸거나 지원하고, 여유가 있는 작업을 쓸데없이 늦게 하지 않는다 (차량 대기 값도 의미를 가짐)
4. 같은 크레인의 본 작업 쌍 제약 (5a)(5b) 와 (11') 을 거리 제한 없이 모든 쌍에 둔다 (유형 기준 조정은 멀리 있는 쌍도 바뀔 수 있어서)

나머지 식 (3)(4)(6)(7)(8)(9)(10)(11)(12), ETD, 처리시간, 리핸들 시작 가능 시각은 ver1 과 같다.
입력은 ver1 인스턴스 JSON (dict) 그대로.

2026-12-11 기본값 변경: 목적은 makespan 하나 (2단계 `lex` 는 옵션, 기본 끔). 담당 크레인도 리핸들을 미리 할 수 있다
(`home_rh_fixed` 기본 False). 리핸들은 시작 가능 시각(적하: AGV 도착 H 전, 반출: 트럭 도착) 이후면 누가 하든 언제든 가능.
"""
from __future__ import annotations

import time
from typing import Any

TYPE_CRANE = {"DS": "SC", "LD": "SC", "GI": "LC", "GO": "LC"}

DEFAULTS: dict[str, Any] = dict(
    allow_assist=True,        # False = 모든 리핸들을 담당 크레인이 (협업 없음)
    home_rh_fixed=False,      # True 면 담당 크레인의 리핸들을 그 본 작업 직전에만 (실제 순서에서 앞선 본 작업들 뒤). 기본 False = 담당 크레인도 미리 할 수 있음
    ld_lookahead=3600.0,      # H (초): 적하 리핸들은 AGV 도착 H 초 전부터 가능
    order_rule="fixed",       # "fixed" | "adjacent" | "type"
    window=1,                 # order_rule = "adjacent" 일 때 K
    type_dist=None,           # order_rule = "type" 일 때 원래 거리 상한 (None = 없음)
    overtake_max=None,        # m: 한 작업을 앞지르는 작업 수 상한 (None = 없음)
    order_cranes=("SC", "LC"),  # 순서 조정을 허용하는 크레인
    obj="makespan",           # "makespan" | "truck_wait"
    lex=False,                # True 면 makespan 을 지키면서 바꾼 쌍 수 · 지원 수 · 시작 시각 합을 줄이는 2단계를 더 푼다. 기본 False = makespan 만
    use_bk=False,             # BK(크레인을 쓸 수 없는 시간) 포함 여부
    time_limit=300.0, lex_time_limit=60.0, threads=0, mip_gap=None, output=0,
)


def _etd(t, tp, v, w, Tasks, delta, cidx, t_hat, lam):
    """ver1 의 compute_etd_paper 와 같은 식."""
    l1_t, l2_t, l1_tp, l2_tp = Tasks[t]["o"], Tasks[t]["d"], Tasks[tp]["o"], Tasks[tp]["d"]
    d = delta[v, w]
    if cidx[v] < cidx[w]:
        base = (l2_t + d - l1_tp) * t_hat
        if l2_t + d > l1_tp: return base
        if (l1_t + d > l1_tp) or (l2_t + d > l2_tp): return base - lam
        return base - 2 * lam
    base = (l1_tp - l2_t + d) * t_hat
    if l2_t - d < l1_tp: return base
    if (l1_t - d < l1_tp) or (l2_t - d < l2_tp): return base - lam
    return base - 2 * lam


def prepare(inst: dict, **opts) -> dict:
    """인스턴스 → 집합 · 파라미터 (솔버와 무관). 검증기도 같이 쓴다."""
    o = {**DEFAULTS, **opts}
    P, blk = inst["params"], inst["block"]
    N = int(blk["n_bay"]); SEA, LAND = 0, N + 1
    init = {"SC": blk.get("sc_init", SEA) if blk.get("sc_init") is not None else SEA,
            "LC": blk.get("lc_init", LAND) if blk.get("lc_init") is not None else LAND}
    ready = {"SC": blk.get("sc_ready") or 0.0, "LC": blk.get("lc_ready") or 0.0}
    t_hat, pick, drop = P["t_hat"], P["pick"], P["drop"]
    lam = pick
    rh_inplace = P.get("rh_inplace", 3)
    rh_handle = P.get("rh_handle") if P.get("rh_handle") is not None else pick + drop
    PICK = {"SC": P.get("pick_sc") or pick, "LC": P.get("pick_lc") or pick}
    DROP = {"SC": P.get("drop_sc") or drop, "LC": P.get("drop_lc") or drop}
    safety = P.get("safety_margin", 1)

    seqs = {"SC": [j for j in inst["seq_sc"] if o["use_bk"] or j["type"] != "BK"],
            "LC": [j for j in inst["seq_lc"] if o["use_bk"] or j["type"] != "BK"]}
    Tasks, M, R, home, parent, prec = {}, [], [], {}, {}, []
    Sequence = {v: [j["id"] for j in s] for v, s in seqs.items()}
    for v, s in seqs.items():
        for job in s:
            t, b, j = job["type"], job["bay"], job["id"]
            assert t == "BK" or TYPE_CRANE[t] == v, f"{j} 는 {v} 의 작업이 아님"
            od = {"DS": (SEA, b), "LD": (b, SEA), "GI": (LAND, b), "GO": (b, LAND)}.get(t) or (b, job["to"])
            Tasks[j] = {"o": od[0], "d": od[1], "a": job.get("a") or 0.0, "type": t, "p": job.get("p")}
            M.append(j); home[j] = v
            rc = int(job.get("r_c") or 0)
            rh_d = job.get("rh_d") or [b] * rc
            assert len(rh_d) == rc, f"{j}: rh_d 길이가 r_c 와 다름"
            prev = None
            for k in range(rc):
                r = f"{j}_r{k + 1}"
                Tasks[r] = {"o": b, "d": rh_d[k], "a": 0.0, "type": "RH"}
                R.append(r); home[r] = v; parent[r] = j
                if prev is not None: prec.append((prev, r))
                prev = r
            if prev is not None: prec.append((prev, j))

    dur = {}
    for i, td in Tasks.items():
        if td["type"] == "BK": dur[i] = td["p"]
        elif td["type"] == "RH": dur[i] = rh_inplace if td["o"] == td["d"] else abs(td["o"] - td["d"]) * t_hat + rh_handle
        else: dur[i] = abs(td["o"] - td["d"]) * t_hat + PICK[home[i]] + DROP[home[i]]
    T = list(Tasks); V = ["SC", "LC"]
    travel = lambda i, j: abs(Tasks[i]["d"] - Tasks[j]["o"]) * t_hat
    first = {(v, i): ready[v] + abs(init[v] - Tasks[i]["o"]) * t_hat for i in T for v in V}
    cidx = {"SC": 1, "LC": 2}
    delta = {(v, w): (safety + 1) * abs(cidx[v] - cidx[w]) for v in V for w in V}
    cand = {i: (list(V) if (i in parent and o["allow_assist"]) else [home[i]]) for i in T}

    a = {i: Tasks[i]["a"] for i in T}
    H = o["ld_lookahead"] or 0.0
    for r in R:
        j = parent[r]
        a[r] = max(0.0, Tasks[j]["a"] - H) if Tasks[j]["type"] == "LD" else Tasks[j]["a"]
    horizon = (sum(dur.values()) + max(a.values()) + max(ready.values()) + len(T) * (LAND - SEA) * t_hat)

    pos = {j: k for v in V for k, j in enumerate(Sequence[v])}
    rule = o["order_rule"]

    def swappable(i, j):
        if home[i] != home[j] or i == j or home[i] not in o["order_cranes"]: return False
        if Tasks[i]["type"] == "BK" or Tasks[j]["type"] == "BK": return False
        dist = abs(pos[i] - pos[j])
        if rule == "adjacent": return dist <= int(o["window"])
        if rule == "type":
            return Tasks[i]["type"] != Tasks[j]["type"] and (o["type_dist"] is None or dist <= int(o["type_dist"]))
        return False

    fixed_pairs, swap_pairs = [], []      # (i, j): i 가 원래 앞
    for v in V:
        s = Sequence[v]
        for k in range(len(s)):
            for l in range(k + 1, len(s)):
                (swap_pairs if swappable(s[k], s[l]) else fixed_pairs).append((s[k], s[l]))
    # 고정 쌍은 이행성으로 따라오는 것을 뺀다: 사이에 둘 다와 고정 관계인 작업이 있으면 생략
    fixed_set = set(fixed_pairs)
    slim = []
    for (i, j) in fixed_pairs:
        v = home[i]; s = Sequence[v]
        if any((i, m) in fixed_set and (m, j) in fixed_set for m in s[pos[i] + 1:pos[j]]): continue
        slim.append((i, j))

    seq_pairs = []
    for x, i in enumerate(T):
        for j in T[x + 1:]:
            if i in home and j in home and i not in parent and j not in parent: continue
            if set(cand[i]) & set(cand[j]): seq_pairs.append((i, j))

    iv = {t: (min(d["o"], d["d"]), max(d["o"], d["d"])) for t, d in Tasks.items()}
    theta = []
    for t in T:
        for tp in T:
            if t == tp or Tasks[t]["type"] == "BK" or Tasks[tp]["type"] == "BK": continue
            for v in cand[t]:
                for w in cand[tp]:
                    if v == w: continue
                    if cidx[v] < cidx[w]:
                        if iv[t][1] + delta[v, w] > iv[tp][0]: theta.append((t, tp, v, w))
                    elif iv[t][0] - delta[v, w] < iv[tp][1]: theta.append((t, tp, v, w))
    etd = {k: _etd(*k, Tasks, delta, cidx, t_hat, lam) for k in theta}
    return dict(o=o, Tasks=Tasks, M=M, R=R, T=T, V=V, home=home, parent=parent, prec=prec, dur=dur, travel=travel,
                first=first, cand=cand, a=a, horizon=horizon, pos=pos, Sequence=Sequence, swappable=swappable,
                fixed_pairs=slim, fixed_all=fixed_pairs, swap_pairs=swap_pairs, seq_pairs=seq_pairs, theta=theta, etd=etd,
                PICK=PICK, t_hat=t_hat, delta=delta, cidx=cidx, lam=lam)


def solve(inst: dict, **opts) -> dict:
    import gurobipy as gp
    from gurobipy import GRB
    D = prepare(inst, **opts); o = D["o"]
    Tasks, M, R, T, V, home, parent = D["Tasks"], D["M"], D["R"], D["T"], D["V"], D["home"], D["parent"]
    dur, travel, cand, a, BigM, pos = D["dur"], D["travel"], D["cand"], D["a"], D["horizon"], D["pos"]
    t0 = time.time()
    md = gp.Model("ver2")
    md.Params.OutputFlag = int(o["output"])
    if o["threads"]: md.Params.Threads = int(o["threads"])
    if o["mip_gap"] is not None: md.Params.MIPGap = float(o["mip_gap"])
    # Big-M 제약에서 이진 변수가 1e-5 만큼 어긋나면 시각이 0.01초쯤 틀어진다 (2026-12-10 서버 결과 12건) → 정수 조건을 엄격하게
    md.Params.IntegralityFocus = 1
    md.Params.IntFeasTol = 1e-9

    x = md.addVars([(r, v) for r in R for v in cand[r]], vtype=GRB.BINARY, name="x")
    y = md.addVars([(i, j) for (i, j) in D["seq_pairs"]] + [(j, i) for (i, j) in D["seq_pairs"]], vtype=GRB.BINARY, name="y")
    zk = sorted({(i, j) for (i, j, v, w) in D["theta"]} | {(j, i) for (i, j, v, w) in D["theta"]})
    z = md.addVars(zk, vtype=GRB.BINARY, name="z")
    sw = md.addVars(D["swap_pairs"], vtype=GRB.BINARY, name="w")     # 1 = 원래 앞인 i 가 실제로도 먼저
    s = md.addVars(T, lb=0.0, name="s")
    cmax = md.addVar(name="makespan")
    X = lambda i, v: (x[i, v] if (i, v) in x else 0) if i in parent else (1 if home[i] == v else 0)

    for r in R: md.addConstr(gp.quicksum(x[r, v] for v in cand[r]) == 1, name=f"3_{r}")
    for i in T:                                                                           # (4)
        for v in cand[i]:
            if i in parent: md.addConstr(D["first"][v, i] <= s[i] + BigM * (1 - x[i, v]), name=f"4_{i}_{v}")
            else: md.addConstr(s[i] >= D["first"][v, i], name=f"4_{i}")
    for (i, j) in D["fixed_pairs"]:                                                       # (5a)
        md.addConstr(s[i] + dur[i] + travel(i, j) <= s[j], name=f"5a_{i}_{j}")
    for (i, j) in D["swap_pairs"]:                                                        # (5b)
        md.addConstr(s[i] + dur[i] + travel(i, j) <= s[j] + BigM * (1 - sw[i, j]), name=f"5b_{i}_{j}")
        md.addConstr(s[j] + dur[j] + travel(j, i) <= s[i] + BigM * sw[i, j], name=f"5b_{j}_{i}")
    for (i, j) in D["seq_pairs"]:                                                         # (6)
        for v in set(cand[i]) & set(cand[j]):
            md.addConstr(X(i, v) + X(j, v) - 1 <= y[i, j] + y[j, i], name=f"6a_{i}_{j}_{v}")
            md.addConstr(s[i] + dur[i] + travel(i, j) <= s[j] + BigM * (3 - y[i, j] - X(i, v) - X(j, v)), name=f"6b_{i}_{j}_{v}")
            md.addConstr(s[j] + dur[j] + travel(j, i) <= s[i] + BigM * (3 - y[j, i] - X(i, v) - X(j, v)), name=f"6b_{j}_{i}_{v}")
    for (i, j, v, w) in D["theta"]:                                                       # (7)(8)
        md.addConstr(X(i, v) + X(j, w) - 1 <= z[i, j] + z[j, i], name=f"7_{i}_{j}_{v}_{w}")
        md.addConstr(s[i] + dur[i] + D["etd"][i, j, v, w] <= s[j] + BigM * (3 - z[i, j] - X(i, v) - X(j, w)), name=f"8_{i}_{j}_{v}_{w}")
    for i in T:                                                                           # (9)(10)(12)
        md.addConstr(s[i] >= a[i], name=f"9_{i}")
        md.addConstr(s[i] <= BigM, name=f"10_{i}")
        md.addConstr(cmax >= s[i] + dur[i], name=f"12_{i}")
    for (i, j) in D["prec"]: md.addConstr(s[i] + dur[i] <= s[j], name=f"11_{i}_{j}")       # (11)
    if o["home_rh_fixed"]:                                                                # (11')
        fixed_all = set(D["fixed_all"])
        for r in R:
            v, j = home[r], parent[r]
            for m in D["Sequence"][v]:
                if m == j: continue
                if (m, j) in sw or (j, m) in sw:
                    before = sw[m, j] if (m, j) in sw else 1 - sw[j, m]
                    md.addConstr(s[m] + dur[m] + travel(m, r) <= s[r] + BigM * (1 - x[r, v]) + BigM * (1 - before), name=f"11b_{r}_{m}")
                elif (m, j) in fixed_all:
                    md.addConstr(s[m] + dur[m] + travel(m, r) <= s[r] + BigM * (1 - x[r, v]), name=f"11b_{r}_{m}")
    # 추월 상한: j 를 앞지르는 작업 수 = 원래 j 뒤인데 먼저 하는 작업 수
    if o["overtake_max"] is not None:
        later = {}
        for (i, j) in D["swap_pairs"]: later.setdefault(i, []).append(j)
        for i, js in later.items():
            if len(js) > int(o["overtake_max"]):
                md.addConstr(gp.quicksum(1 - sw[i, j] for j in js) <= int(o["overtake_max"]), name=f"ot_{i}")

    trucks = [j for j in M if Tasks[j]["type"] != "BK"]
    out_t = lambda j: s[j] + D["PICK"][home[j]] if Tasks[j]["type"] in ("DS", "GI") else s[j] + dur[j]
    wait = gp.quicksum(out_t(j) - a[j] for j in trucks)
    n_sw = gp.quicksum(1 - sw[p] for p in D["swap_pairs"]) if D["swap_pairs"] else gp.LinExpr()
    main_obj = cmax if o["obj"] == "makespan" else wait + 1e-3 * cmax
    md.setObjective(main_obj, GRB.MINIMIZE)
    md.Params.TimeLimit = float(o["time_limit"])
    md.optimize()
    res = dict(status={GRB.OPTIMAL: "OPTIMAL", GRB.TIME_LIMIT: "TIME_LIMIT", GRB.INFEASIBLE: "INFEASIBLE"}.get(md.Status, str(md.Status)),
               n_main=len(M), n_rh=len(R), n_vars=md.NumVars, n_bin=md.NumBinVars, n_cons=md.NumConstrs,
               swap_pairs=len(D["swap_pairs"]), time_main=round(md.Runtime, 3))
    if md.SolCount == 0:
        res["time_total"] = round(time.time() - t0, 3); return res
    res.update(obj=md.ObjVal, bound=md.ObjBound, gap=md.MIPGap)
    if o["lex"]:
        keep = md.ObjVal
        md.addConstr(main_obj <= keep + max(1e-6, 1e-9 * abs(keep)), name="lex_keep")
        early = gp.quicksum(s[i] for i in T) * (0.5 / max(1.0, len(T) * BigM))     # 모든 작업을 가능한 한 일찍 (대기 값이 의미를 갖도록)
        n_as = gp.quicksum(x[r, v] for r in R for v in cand[r] if v != home[r])
        md.setObjective(n_sw + n_as + early, GRB.MINIMIZE)
        md.Params.TimeLimit = float(o["lex_time_limit"]); md.Params.MIPGap = 0.0; md.Params.MIPGapAbs = 1e-4
        md.optimize()
        res.update(lex_status={GRB.OPTIMAL: "OPTIMAL", GRB.TIME_LIMIT: "TIME_LIMIT"}.get(md.Status, str(md.Status)), time_lex=round(md.Runtime, 3))
    S = {i: s[i].X for i in T}
    crane = {i: (home[i] if i not in parent else next(v for v in cand[i] if x[i, v].X > 0.5)) for i in T}
    swapped = [(i, j) for (i, j) in D["swap_pairs"] if sw[i, j].X < 0.5]
    by = {}
    for i, j in swapped:
        k = "-".join(sorted((Tasks[i]["type"], Tasks[j]["type"]))); by[k] = by.get(k, 0) + 1
    over = {}
    for i, j in swapped: over[i] = over.get(i, 0) + 1
    tw = {j: (S[j] + D["PICK"][home[j]] if Tasks[j]["type"] in ("DS", "GI") else S[j] + dur[j]) - a[j] for j in trucks}
    res.update(
        makespan=max(S[i] + dur[i] for i in T),
        makespan_sc=max([S[i] + dur[i] for i in T if crane[i] == "SC"], default=0.0),
        makespan_lc=max([S[i] + dur[i] for i in T if crane[i] == "LC"], default=0.0),
        truck_wait=sum(tw.values()), truck_wait_max=max(tw.values(), default=0.0),
        n_assist=sum(1 for r in R if crane[r] != home[r]), n_swaps=len(swapped), swaps_by_type=by,
        max_overtaken=max(over.values(), default=0),
        empty_travel=_empty(D, S, crane),
        schedule=[dict(task=i, crane=crane[i], home=home[i], type=Tasks[i]["type"], o=Tasks[i]["o"], d=Tasks[i]["d"],
                       a=a[i], start=round(S[i], 3), end=round(S[i] + dur[i], 3)) for i in sorted(T, key=lambda t: S[t])],
        time_total=round(time.time() - t0, 3))
    return res


def _empty(D, S, crane):
    """크레인별 빈 주행 시간 합 (해에서 실제 작업 순서대로)."""
    tot = 0.0
    for v in D["V"]:
        seq = sorted([i for i in D["T"] if crane[i] == v], key=lambda t: S[t])
        for i, j in zip(seq, seq[1:]): tot += D["travel"](i, j)
    return tot


def verify(inst: dict, res: dict, **opts) -> list[str]:
    """해가 규칙을 지키는지 독립 검사 (솔버 변수 없이 일정만 보고). 문제가 없으면 빈 목록."""
    D = prepare(inst, **opts); o = D["o"]; Tasks, dur, home, parent, pos = D["Tasks"], D["dur"], D["home"], D["parent"], D["pos"]
    sch = {r["task"]: r for r in res["schedule"]}; err = []; eps = 2e-3        # 일정은 소수 셋째 자리까지 반올림해 넘긴다
    S = {i: sch[i]["start"] for i in D["T"]}; cr = {i: sch[i]["crane"] for i in D["T"]}
    for i in D["T"]:
        if S[i] < D["a"][i] - eps: err.append(f"{i}: 시작 가능 시각 전에 시작")
        if S[i] < D["first"][cr[i], i] - eps: err.append(f"{i}: 첫 이동 시간 부족")
        if i not in parent and cr[i] != home[i]: err.append(f"{i}: 본 작업이 다른 크레인에")
        if i in parent and not o["allow_assist"] and cr[i] != home[i]: err.append(f"{i}: 협업 없음인데 지원")
    for v in D["V"]:
        seq = sorted([i for i in D["T"] if cr[i] == v], key=lambda t: S[t])
        for i, j in zip(seq, seq[1:]):
            if S[i] + dur[i] + D["travel"](i, j) > S[j] + eps: err.append(f"{v}: {i} → {j} 겹침")
    for i, j in D["prec"]:
        if S[i] + dur[i] > S[j] + eps: err.append(f"선행 {i} → {j} 위반")
    for i in D["T"]:                                                   # 간섭 (ETD)
        for j in D["T"]:
            if i == j or cr[i] == cr[j] or (i, j, cr[i], cr[j]) not in D["etd"]: continue
            if S[i] <= S[j] and S[i] + dur[i] + D["etd"][i, j, cr[i], cr[j]] > S[j] + eps:
                if not (S[j] + dur[j] + D["etd"][j, i, cr[j], cr[i]] <= S[i] + eps): err.append(f"간섭 {i}({cr[i]}) / {j}({cr[j]})")
    over = {}
    for v in D["V"]:
        mains = D["Sequence"][v]
        for x in range(len(mains)):
            for y in range(x + 1, len(mains)):
                i, j = mains[x], mains[y]
                if S[j] < S[i] - eps:                                  # 원래 뒤인 j 가 먼저
                    if not D["swappable"](i, j): err.append(f"{v}: 바꿀 수 없는 쌍 {i} / {j} 의 순서가 바뀜")
                    over[i] = over.get(i, 0) + 1
    if o["overtake_max"] is not None:
        for i, k in over.items():
            if k > int(o["overtake_max"]): err.append(f"{i}: {k}번 추월당함 (상한 {o['overtake_max']})")
    if o["home_rh_fixed"]:
        for r in D["R"]:
            if cr[r] != home[r]: continue
            j = parent[r]
            for m in D["Sequence"][home[r]]:
                if m != j and S[m] < S[j] - eps and S[m] + dur[m] + D["travel"](m, r) > S[r] + eps:
                    err.append(f"{r}: 담당 크레인의 리핸들이 앞선 본 작업 {m} 보다 먼저")
    mk = max(S[i] + dur[i] for i in D["T"])
    if abs(mk - res["makespan"]) > 1e-3: err.append("makespan 불일치")
    return err
