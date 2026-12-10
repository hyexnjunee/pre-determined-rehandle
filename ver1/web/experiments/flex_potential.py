"""지시가 먼저 내려오는 블록 안 이적(RL · RH)을 '누가 · 언제 할지' 고르면 얼마나 줄어드는지 어림한다 (2026-11-27, 휴리스틱 시험판).

지금 모형에서 RL · RH 는 BK(크레인을 쓸 수 없는 시간)로 실제 크레인 · 실제 자리에 고정돼 있다. 여기서는
  - 처리시간을 모형 식으로 (같은 bay rh_inplace, 아니면 |o−d| t̂ + rh_handle)
  - 시작 가능 = 작업 생성 시각 (없으면 실제 시작), 상대 크레인과 간섭 계산 포함
  - 기한: act = 실제로 끝난 시각 (기준 일정에서 더 늦게 끝났으면 그 시각), win = 구간 끝 (같은 보정)
으로 두고, 이적 하나씩 두 크레인의 모든 자리에 넣어 보며 Σ 트럭 대기가 줄면 옮긴다 (원래 크레인 rehandle 묶음 사이에는 못 넣음).
정적(모든 정보를 처음부터 앎) 설정이라 롤링 값보다 크게 나오는 상한 성격. 수리모형 · 롤링 · 웹에는 아직 없음.

    python experiments/flex_potential.py --files "data/instance_sets/exp2026_3h/exp2026_*.json" --out out/flex --workers 2
"""
import argparse, ast, contextlib, copy, glob, io, json, os, sys, time
from dataclasses import replace
from multiprocessing import Pool
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.schema import Instance                                   # noqa: E402
from app.methods.rules import tasks_of, objective                 # noqa: E402
from app.methods.decoder import decode                            # noqa: E402
from app.registry import build_registry                           # noqa: E402

H = 3600.0
INF = float("inf")


def seqs_of(schedule):
    out = {"SC": [], "LC": []}
    for e in sorted(schedule, key=lambda e: e.start):
        out[e.crane].append(e.task)
    return out


def flex_search(inst, tasks, prec, seqs, fx, due, limit):
    """fx 이적을 하나씩 가장 좋은 (크레인, 자리)로. 반환: 값, 순서, 시작 시각, 통계"""
    def ev(sq, rollout=True):
        st = decode(inst, tasks, sq, prec, "truck_wait", rollout=rollout)
        if st is None or any(st[t] + tasks[t].duration > due[t] + 1e-6 for t in fx):
            return INF, None
        return objective(inst, tasks, st, "truck_wait"), st
    val, st = ev(seqs)
    if st is None:
        return None
    seqs = {c: list(s) for c, s in seqs.items()}
    t_end, n_eval = time.perf_counter() + limit, 0
    improved = True
    while improved and time.perf_counter() < t_end:
        improved = False
        for t in sorted(fx, key=lambda t: -tasks[t].duration):
            cur_c = next(c for c in seqs if t in seqs[c]); cur_k = seqs[cur_c].index(t)
            base = {c: [x for x in s if x != t] for c, s in seqs.items()}
            cands = []
            for c in ("SC", "LC"):
                s = base[c]
                for k in range(len(s) + 1):
                    if k > 0 and tasks[s[k - 1]].type == "RH" and tasks[s[k - 1]].home == c:
                        continue                               # 원래 크레인 rehandle 묶음 안 (11')
                    if k > 0 and st[s[k - 1]] > due[t]: continue          # 시각 창 밖 자리는 건너뜀
                    if k < len(s) and st[s[k]] + tasks[s[k]].duration < tasks[t].ready - 1e-6: continue
                    if (c, k) == (cur_c, cur_k): continue
                    sq = dict(base); sq[c] = s[:k] + [t] + s[k:]
                    v, _ = ev(sq, rollout=False); n_eval += 1       # 빠른 디코더로 거르고
                    if v < INF: cands.append((v, c, k))
                if time.perf_counter() > t_end: break
            best = None
            for v, c, k in sorted(cands)[:4]:                    # 상위 몇 개만 정확히
                sq = dict(base); sq[c] = base[c][:k] + [t] + base[c][k:]
                v2, st2 = ev(sq); n_eval += 1
                if v2 < val - 1e-6 and (best is None or v2 < best[0]): best = (v2, sq, st2)
            if best:
                val, seqs, st = best[0], {c: list(s) for c, s in best[1].items()}, best[2]; improved = True
    return val, seqs, st, n_eval


def one(args):
    f, limit = args
    d = json.load(open(f)); inst = Instance.from_dict(d)
    bk = d["meta"].get("bk") or {}
    bk = ast.literal_eval(bk) if isinstance(bk, str) else bk
    flex = bk.get("flex") or {}
    p, T = inst.params, float(d["meta"].get("time_window") or 10800)
    act_start = {}
    for seq in (inst.seq_sc, inst.seq_lc):
        for jb in seq:
            if jb.id in flex:
                act_start[jb.id] = float(jb.a or 0)
                jb.p = p.rh_inplace if jb.to == jb.bay else abs(jb.to - jb.bay) * p.t_hat + p.rh_h()   # 모형 식 처리시간
    row = {"instance": d["id"], "group": d["meta"].get("group"), "n_fx": len(flex), "n_rl": sum(v["kind"] == "RL" for v in flex.values())}
    tasks0, seqs0, prec = tasks_of(inst, True, H)
    home0 = {t: c for c, s in seqs0.items() for t in s}
    reg = one.reg
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        r = reg["rule_ls"].solve(inst, {"objective": "truck_wait", "time_limit": 3})
    bases = {"nohelp": seqs0, "rls": seqs_of(r.schedule)}
    tasksF = dict(tasks0)
    for t, v in flex.items():
        rel = v.get("rel")
        tasksF[t] = replace(tasks0[t], type="FX", ready=max(0.0, rel) if rel is not None else act_start[t])
    for name, sq in bases.items():
        st0 = decode(inst, tasks0, sq, prec, "truck_wait"); row[f"{name}_bk"] = objective(inst, tasks0, st0, "truck_wait")
        stF = decode(inst, tasksF, sq, prec, "truck_wait")
        if stF is None: continue
        row[f"{name}_fixed"] = objective(inst, tasksF, stF, "truck_wait")
        for rule in ("act", "win"):
            due = {t: max((flex[t].get("end") if flex[t].get("end") is not None else T) if rule == "act" else T, stF[t] + tasksF[t].duration) for t in flex}
            out = flex_search(inst, tasksF, prec, sq, list(flex), due, limit) if flex else (row[f"{name}_fixed"], sq, stF, 0)
            if out is None: continue
            val, s2, st2, n_eval = out
            now = {t: c for c, s in s2.items() for t in s}
            row[f"{name}_{rule}"] = val; row[f"{name}_{rule}_other"] = sum(now[t] != home0[t] for t in flex)
            row[f"{name}_{rule}_shift"] = sum(abs(st2[t] - stF[t]) > 60 for t in flex); row[f"{name}_{rule}_eval"] = n_eval
    return row


def init():
    one.reg = build_registry(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "model"))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--files", required=True); ap.add_argument("--out", default="out/flex"); ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--limit", type=float, default=20.0, help="이적 탐색 시간 제한 (초, 설정 하나당)")
    a = ap.parse_args()
    import pandas as pd
    fs = sorted(glob.glob(a.files)); os.makedirs(a.out, exist_ok=True)
    t = time.time()
    with Pool(a.workers, initializer=init) as pool:
        rows = []
        for i, r in enumerate(pool.imap_unordered(one, [(f, a.limit) for f in fs]), 1):
            rows.append(r); print(f"[{i}/{len(fs)}] {r['instance']} fx={r['n_fx']} rls {r.get('rls_fixed', 0):.0f} → act {r.get('rls_act', 0):.0f} · win {r.get('rls_win', 0):.0f}", flush=True)
    df = pd.DataFrame(rows).sort_values("instance"); df.to_csv(os.path.join(a.out, "results.csv"), index=False)
    print(f"끝 {time.time() - t:.0f}s → {a.out}/results.csv")
