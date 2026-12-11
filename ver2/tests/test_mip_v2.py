"""ver2 MIP 검사.
(1) ver1 노트북(보완 ver)과 같은 값이 나오는지: order_rule fixed = K 0, adjacent = K 1  (노트북 경로를 주면 실행)
(2) 규칙 사이의 대소 관계, 독립 검증기 통과, 추월 상한
사용: python tests/test_mip_v2.py [ver1 노트북 경로]
"""
import json, os, random, re, sys, io, contextlib
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, ".."))
from model.mip_v2 import solve, verify

def tiny(seed, n=4, gap=60):
    rng = random.Random(seed); N = 30
    def side(types, rhp):
        out, cnt, t = [], {}, 0.0
        for k in range(n):
            ty = rng.choice(types); cnt[ty] = cnt.get(ty, 0) + 1; bay = rng.randint(1, N)
            rc = rng.randint(1, 2) if (ty in ("LD", "GO") and rng.random() < rhp) else 0
            rh_d = [min(N, max(1, bay + rng.choice((-3, 0, 2)))) for _ in range(rc)] or None
            out.append({"id": f"{ty}_{cnt[ty]}", "type": ty, "bay": bay, "r_c": rc, "rh_d": rh_d, "a": round(t, 1)})
            t += rng.expovariate(1 / gap)
        return out
    return {"id": f"tiny{seed}", "block": {"n_bay": N, "sc_init": 0, "lc_init": N + 1},
            "params": {"t_hat": 2.0, "pick": 20, "drop": 30, "safety_margin": 2, "rh_inplace": 40, "rh_handle": 45},
            "seq_sc": side(("LD", "DS"), 0.5), "seq_lc": side(("GO", "GI"), 0.7)}

def reference(nb_path, inst, K, assist, H, obj="makespan"):
    """ver1 노트북의 코드 셀을 그대로 실행해 목적값을 얻는다."""
    nb = json.load(open(nb_path, encoding="utf8"))
    cells = ["".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"]
    P = inst["params"]
    def seq(js):
        return "{" + ", ".join('"%s": %r' % (j["id"], {k: v for k, v in j.items() if k != "id" and v is not None}) for j in js) + "}"
    data = cells[0]
    data = re.sub(r"N_BAY\s*=\s*\d+", f"N_BAY   = {inst['block']['n_bay']}", data, count=1)
    data = re.sub(r"Seq_SC = \{.*?\n\}\n", "Seq_SC = " + seq(inst["seq_sc"]) + "\n", data, flags=re.S)
    data = re.sub(r"Seq_LC = \{.*?\n\}\n", "Seq_LC = " + seq(inst["seq_lc"]) + "\n", data, flags=re.S)
    par = cells[2]
    for k, v in (("safety_margin", P["safety_margin"]), ("t_hat", P["t_hat"]), ("pick", P["pick"]), ("drop", P["drop"]),
                 ("rh_inplace", P["rh_inplace"]), ("rh_handle", P["rh_handle"]), ("ALLOW_ASSIST", assist), ("OBJ", repr(obj)),
                 ("LD_LOOKAHEAD", H), ("SWAP_WINDOW", K)):
        par, n = re.subn(rf"(?m)^{k}\s*=\s*[^#\n]*", f"{k} = {v}  ", par, count=1); assert n == 1, k
    solve_cell = cells[7].replace("model.Params.OutputFlag = 1", "model.Params.OutputFlag = 0")
    ns = {}
    with contextlib.redirect_stdout(io.StringIO()):
        for c in (data, cells[1], par, cells[3], cells[4], cells[5], cells[6], solve_cell): exec(c, ns)
    return ns["makespan"].X if obj == "makespan" else ns["model"].ObjVal

def main():
    nb = sys.argv[1] if len(sys.argv) > 1 else None
    ok = True
    for seed in range(1, 9):
        inst = tiny(seed)
        base = dict(ld_lookahead=120, time_limit=60, lex_time_limit=20, home_rh_fixed=True, lex=True)   # ver1 과 같은 가정
        r = {}
        for assist in (False, True):
            for rule, kw in (("fixed", {}), ("adjacent", {"window": 1}), ("type", {}), ("type_m1", {"overtake_max": 1})):
                o = dict(base, allow_assist=assist, order_rule=rule.split("_")[0], **kw)
                res = solve(inst, **o); err = verify(inst, res, **o)
                r[assist, rule] = res
                if err or res["status"] != "OPTIMAL": ok = False; print("  !!", seed, assist, rule, res["status"], err[:3])
        for assist in (False, True):
            f, a_, t, t1 = (r[assist, k]["makespan"] for k in ("fixed", "adjacent", "type", "type_m1"))
            if not (a_ <= f + 1e-4 and t <= t1 + 1e-4 <= f + 2e-4): ok = False; print("  !! 대소 관계", seed, assist, f, a_, t, t1)
            if r[assist, "type_m1"]["max_overtaken"] > 1: ok = False; print("  !! 추월 상한", seed)
            if any(k in ("LD-LD", "DS-DS", "GI-GI", "GO-GO") for k in r[assist, "type"]["swaps_by_type"]): ok = False; print("  !! 같은 유형 교환", seed)
        for k in ("fixed", "adjacent", "type"):
            if r[True, k]["makespan"] > r[False, k]["makespan"] + 1e-4: ok = False; print("  !! 협업이 더 나쁨", seed, k)
        # 새 기본값 (담당 크레인도 미리 · makespan 만): 예전 가정보다 나쁠 수 없고, 사전 정보가 있으면 없을 때보다 나쁠 수 없다
        for assist in (False, True):
            new = dict(ld_lookahead=120, time_limit=60, allow_assist=assist, order_rule="fixed")
            f1 = solve(inst, **new); f0 = solve(inst, **dict(new, ld_lookahead=0))
            e1 = verify(inst, f1, **new); e0 = verify(inst, f0, **dict(new, ld_lookahead=0))
            if e1 or e0: ok = False; print("  !! 새 기본값 검증", seed, assist, (e1 + e0)[:2])
            if f1["makespan"] > r[assist, "fixed"]["makespan"] + 1e-3: ok = False; print("  !! 미리 할 수 있는데 더 나쁨", seed, assist)
            if f1["makespan"] > f0["makespan"] + 1e-3: ok = False; print("  !! 사전 정보가 있는데 더 나쁨", seed, assist)
        line = f"seed {seed}: " + " | ".join(f"{'협업' if a else '없음'} {k} {r[a, k]['makespan']:.0f} (교환 {r[a, k]['n_swaps']}, 지원 {r[a, k]['n_assist']})" for a in (False, True) for k in ("fixed", "adjacent", "type"))
        if nb:
            for assist in (False, True):
                for K, rule in ((0, "fixed"), (1, "adjacent")):
                    ref = reference(nb, inst, K, assist, 120)
                    if abs(ref - r[assist, rule]["makespan"]) > 1e-3: ok = False; print(f"  !! ver1 과 다름 seed {seed} 협업 {assist} K {K}: ver1 {ref:.2f} / ver2 {r[assist, rule]['makespan']:.2f}")
            line += " | ver1 일치 확인"
        print(line)
    print("모두 통과" if ok else "실패 있음"); sys.exit(0 if ok else 1)

if __name__ == "__main__":
    main()
