"""
MIP 크기 · 계산 시간 측정 (실험할 MIP 4종 A~D)
================================================

    A  비교군        coop_swap, allow_assist=False, swap_window=0   (분리 표현, 지원·교환 없음)
    B  협업          coop_swap, allow_assist=True,  swap_window=0
    C  교환만        coop_swap, allow_assist=False, swap_window=K
    D  협업 + 교환   coop_swap, allow_assist=True,  swap_window=K
    A0 비교군(집계)  baseline 노트북 (rehandle 을 본 작업 처리시간에 포함, 현재 운영 재현용)

모두 보완 ver 노트북(Reha_Crane_predetermined_swap.ipynb) 하나로 만든다 (K=0 = 원본 협업 노트북과 같은 식).

사용
----
  # 1) 크기만 (풀지 않음): 실험 세트 전체
  python experiments/bench_mip.py size --sets real2026_3h,real2026_5h --out out/mip_size.csv

  # 2) 부분 문제 계산 시간: 실데이터 구간에서 크레인별 앞 k개 작업만 잘라 풂 (롤링 재계획 1회와 같은 크기)
  python experiments/bench_mip.py time --sets real2026_3h --k 2,4,6,8,10,12 --windows 3 \
         --models A,B,C,D --time-limit 60 --threads 16 --out out/mip_time.csv

  # 3) 정적 전체 문제 (서버): 세트 전체를 시간 제한까지
  python experiments/bench_mip.py time --sets real2026_3h --k all --models A0,A,B,C,D --time-limit 900 --threads 16

  # 4) 작업 수별 계산 시간 (2026-12-01): scale2026 세트 = 본 작업 N = 10 ~ 100 으로 자른 46개 (make_scale_sets.py)
  python experiments/bench_mip.py time --sets scale2026 --k all --bk bk --models A0,A,B,C,D --time-limit 900 --threads 16 \
         --out experiments/out/mip_time_scale.csv
  #    오래 걸리므로 tmux 안에서 돌린다 (ssh 가 끊기면 같이 죽는다). 멈췄으면 같은 명령에 --resume 을 붙여 이어서.
  #    끝나면 요약이 화면에 나오고 mip_time_scale_summary.csv · mip_time_scale_report.html 이 같이 생긴다. 돌리는 중이나 나중에 다시 만들려면:
  python experiments/bench_mip.py report --out experiments/out/mip_time_scale.csv

  # 5) 리핸들 수별 계산 시간 (2026-12-02): scale2026r = 리핸들 수 목표 R = 4 ~ 32 로 자른 76개 (make_scale_sets.py --by rehandles)
  #    4) 의 결과에서 최적 여부는 본 작업 수보다 리핸들 수가 갈랐다. 비교군 A0 · A 는 항상 풀리므로 뺀다. 서버에 tmux 가 없으면 nohup.
  nohup python experiments/bench_mip.py time --sets scale2026r --k all --bk bk --models B,C,D --time-limit 300 --threads 16 \
         --out experiments/out/mip_time_scale_r.csv --resume > experiments/out/mip_time_scale_r.log 2>&1 &
  #    (Gurobi 없는 컴퓨터에서는 python experiments/mip_time_report.py <CSV>)

결과 파일 (--out, 인스턴스 하나가 끝날 때마다 다시 씀 → 돌리는 중에도 열어 볼 수 있음)
  한 행 = 인스턴스 × BK 모드 × 모델. instance · bk · model · n_main(본 작업 + BK) · n_bk · n_rh(리핸들) · vars · bin_vars · constrs ·
  status(OPTIMAL | TIME_LIMIT) · time_s(솔버 계산 시간) · nodes · obj · bound · gap(시간 제한에 걸렸을 때 남은 차이, 0.05 = 5 %)
보고서 (report): 모델별로 최적해를 구한 본 작업 수, N 별 계산 시간 그림, 구간 × N 표, 목적함수 값 (mip_time_report.py 참고)

--solver highs 이면 Gurobi 로 만든 같은 모형을 MPS 로 내보내 HiGHS 로 푼다 (Gurobi 라이선스가 없거나 크기 제한일 때 경향 확인용).

크레인을 쓸 수 없는 시간 BK (2026-11-26): exp2026 은 BK 를 넣은 한 벌. --bk both(기본)면 인스턴스마다 BK 포함 · 본 작업만
두 모형을 같이 만들어 행에 bk 열을 남긴다 (--bk bk | main 으로 하나만). --k 는 본 작업 수 (사이의 BK 는 함께 들어감).
"""

from __future__ import annotations

import argparse
import copy
import csv
import json
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.dirname(HERE)
sys.path.insert(0, WEB)

from app import nbrunner as nb                      # noqa: E402
from app.schema import BK_MODES, Instance           # noqa: E402
from app.methods.baseline import BaselineRehandle   # noqa: E402
from app.methods.coop_swap import CoopSwap          # noqa: E402

NB_DIR = os.path.normpath(os.path.join(WEB, "..", "model"))
SETS_DIR = os.path.join(WEB, "data", "instance_sets")

MODELS = {
    "A0": ("baseline", {}),
    "A": ("swap", {"allow_assist": False, "swap_window": 0}),
    "B": ("swap", {"allow_assist": True, "swap_window": 0}),
    "C": ("swap", {"allow_assist": False, "swap_window": None}),   # None = --K
    "D": ("swap", {"allow_assist": True, "swap_window": None}),
}
COMMON = {"objective": "truck_wait", "home_rh_fixed": True,
          "ld_lookahead_min": 60, "draw_notebook_figure": False, "mip_gap": 0.0}


def load_set(name: str) -> list[Instance]:
    d = os.path.join(SETS_DIR, name)
    out = []
    for fn in sorted(os.listdir(d)):
        if fn.endswith(".json") and fn != "index.json":
            with open(os.path.join(d, fn), encoding="utf-8") as f:
                inst = Instance.from_dict(json.load(f))
            inst.meta = dict(inst.meta or {}, _set=name, _file=fn)
            out.append(inst)
    return out


def _main_slice(seq, start: int, k: int):
    """start 번째부터 k 개 본 작업 (그 사이의 BK = 크레인을 쓸 수 없는 시간 도 함께)."""
    idx = [i for i, j in enumerate(seq) if j.type != "BK"]
    if start >= len(idx):
        return []
    return seq[idx[start]:idx[min(len(idx), start + k) - 1] + 1]


def n_main(seq) -> int:
    return sum(1 for j in seq if j.type != "BK")


def truncate(inst: Instance, k: int, start: int = 0) -> Instance:
    """크레인별로 start 번째부터 k 개 본 작업만 (롤링 재계획 1회의 부분 문제와 같은 꼴).
    도착 시각은 잘라낸 첫 작업 기준으로 옮긴다 (음수는 0)."""
    sub = copy.deepcopy(inst)
    sub.seq_sc = _main_slice(sub.seq_sc, start, k)
    sub.seq_lc = _main_slice(sub.seq_lc, start, k)
    ready = [sub.ready(j) for j in sub.seq_sc + sub.seq_lc]
    t0 = min(ready) if ready else 0.0
    for j in sub.seq_sc + sub.seq_lc:
        j.a = max(0.0, float(sub.ready(j)) - t0)
    sub.block.sc_ready = 0.0
    sub.block.lc_ready = 0.0
    return sub


def build(model_key: str, inst: Instance, K: int, threads: int, time_limit: float):
    """노트북 셀을 실행해 Gurobi 모형을 만든다 (optimize 직전에서 멈춤). namespace 를 돌려준다."""
    kind, opts = MODELS[model_key]
    options = dict(COMMON, threads=threads, time_limit=time_limit)
    options.update(opts)
    if options.get("swap_window") is None:
        options["swap_window"] = K
    method = BaselineRehandle(NB_DIR) if kind == "baseline" else CoopSwap(NB_DIR)
    fd, log = tempfile.mkstemp(suffix=".log")
    os.close(fd)
    cells = method.build_cells(inst, options, log)
    cells = [c for c in cells if not (isinstance(c, nb.NBCell) and c.soft)]
    last = cells[-1]
    src = last.source
    cut = src.index("model.optimize(_cranebench_cb)")
    last.source = src[:cut] + "\nmodel.update()\n"
    t0 = time.time()
    outcome = nb.execute_cells(cells, mirror_stdout=False)
    build_s = time.time() - t0
    os.remove(log)
    if not outcome.ok:
        raise RuntimeError(outcome.error)
    ns = outcome.namespace
    ns["_build_s"] = build_s
    ns["_log"] = log
    return ns


def size_row(ns) -> dict:
    m = ns["model"]
    Set_R = ns.get("Set_R", [])
    seq = ns["Sequence"]
    Set_M = ns.get("Set_M") or [j for v in seq for j in seq[v]]
    if not Set_R and "Main_Jobs" in ns:   # 비교군(집계형): rehandle 은 본 작업 안 → 개수만 센다
        Set_R = [f"{j}_r{k}" for j, job in ns["Main_Jobs"].items() for k in range(int(job.get("r_c", 0) or 0))]
    return {
        "n_main": len(Set_M), "n_sc": len(seq.get("SC", [])), "n_lc": len(seq.get("LC", [])),
        "n_rh": len(Set_R), "n_tasks": len(Set_M) + len(Set_R),
        "vars": m.NumVars, "bin_vars": m.NumBinVars, "constrs": m.NumConstrs, "nonzeros": m.NumNZs,
        "n_x": len(ns.get("x", {}) or {}) if "x" in ns else 0,
        "n_y": len(ns.get("y", {}) or {}) if "y" in ns else 0,
        "n_z": len(ns.get("z", {}) or {}) if "z" in ns else 0,
        "n_w": len(ns.get("sw", {}) or {}) if "sw" in ns else 0,
        "n_theta": len(ns.get("Theta", [])),
        "big_m": float(ns.get("BigM", 0.0)),
        "build_s": round(ns["_build_s"], 3),
    }


def fix_home_y(ns) -> int:
    """(검토 중인 축소) 리핸들 r 과 원래 크레인 본 작업 i 의 순서 y 를 상수로 고정.
    HOME_RH_FIXED 이면 r 을 원래 크레인이 할 때 순서가 (5)(11)(11') 로 이미 정해지고,
    다른 크레인이 할 때는 (6) 이 꺼지므로 해집합이 바뀌지 않는다.
    교환(K>0)이면 부모 j 와 2K+1 칸 안의 본 작업은 순서가 바뀔 수 있어 고정하지 않는다."""
    if not ns.get("HOME_RH_FIXED", False):
        return 0
    y, home, parent, seq = ns["y"], ns["home"], ns["parent"], ns["Sequence"]
    K = int(ns.get("SWAP_WINDOW", 0) or 0)
    pos = {j: k for v in seq for k, j in enumerate(seq[v])}
    n = 0
    for r in ns["Set_R"]:
        v, j = home[r], parent[r]
        for i in seq[v]:
            if K > 0 and i != j and abs(pos[i] - pos[j]) <= 2 * K + 1:
                continue
            first, second = (i, r) if pos[i] < pos[j] else (r, i)
            if (first, second) in y:
                y[first, second].LB = 1
                n += 1
            if (second, first) in y:
                y[second, first].UB = 0
    ns["model"].update()
    return n


def solve_gurobi(ns, time_limit: float, threads: int) -> dict:
    m = ns["model"]
    m.Params.OutputFlag = 0
    m.Params.TimeLimit = time_limit
    m.Params.Threads = threads
    m.Params.MIPGap = 0.0
    t0 = time.time()
    m.optimize()
    wall = time.time() - t0
    st = {2: "OPTIMAL", 9: "TIME_LIMIT", 3: "INFEASIBLE"}.get(m.Status, str(m.Status))
    out = {"solver": "gurobi", "status": st, "time_s": round(m.Runtime, 3), "wall_s": round(wall, 3),
           "nodes": int(m.NodeCount), "obj": None, "bound": None, "gap": None}
    if m.SolCount:
        out["obj"] = round(m.ObjVal, 3)
        try:
            out["bound"] = round(m.ObjBound, 3)
            out["gap"] = round(m.MIPGap, 5)
        except Exception:   # 이진변수가 없는 LP (예: 리핸들 없는 구간의 비교군)
            out["bound"], out["gap"] = out["obj"], 0.0
    return out


def solve_highs(ns, time_limit: float, threads: int) -> dict:
    import highspy
    m = ns["model"]
    fd, path = tempfile.mkstemp(suffix=".mps")
    os.close(fd)
    m.write(path)
    h = highspy.Highs()
    h.setOptionValue("output_flag", False)
    h.setOptionValue("time_limit", float(time_limit))
    h.setOptionValue("threads", int(threads))
    h.setOptionValue("mip_rel_gap", 0.0)
    h.readModel(path)
    os.remove(path)
    t0 = time.time()
    h.run()
    wall = time.time() - t0
    ms = h.getModelStatus()
    info = h.getInfo()
    st = h.modelStatusToString(ms)
    st = {"Optimal": "OPTIMAL", "Time limit reached": "TIME_LIMIT", "Infeasible": "INFEASIBLE"}.get(st, st)
    out = {"solver": "highs", "status": st, "time_s": round(wall, 3), "wall_s": round(wall, 3),
           "nodes": int(getattr(info, "mip_node_count", 0) or 0), "obj": None, "bound": None, "gap": None}
    if info.primal_solution_status == 2:
        out["obj"] = round(info.objective_function_value, 3)
        out["bound"] = round(info.mip_dual_bound, 3)
        out["gap"] = round(info.mip_gap, 5)
    return out


def instances_for(args) -> list[tuple[str, str, Instance]]:
    """(이름, BK 모드, 인스턴스). BK 가 있는 인스턴스는 --bk 에 따라 BK 포함 · 본 작업만 으로 나눈다."""
    out = []
    for s in args.sets.split(","):
        for inst in load_set(s.strip()):
            out.append((f"{s}/{inst.meta['_file']}", inst))
    if args.only:
        keep = {v.strip() for v in args.only.split(",")}
        out = [(n, i) for n, i in out if n.split("/")[-1] in keep]
    if args.limit:
        out = out[:args.limit]
    mode = getattr(args, "bk", "both")
    res = []
    for n, inst in out:
        if not inst.num_blocked():
            res.append((n, "", inst))
            continue
        for v in (["bk", "main"] if mode == "both" else [mode]):
            res.append((n, BK_MODES[v], inst if v == "bk" else inst.without_bk()))
    return res


def write_rows(path: str, rows: list[dict]) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    keys = []
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


def cmd_report(args) -> None:
    """--out 의 CSV(time 결과) → 화면 요약 + <이름>_summary.csv + <이름>_report.html (mip_time_report.py)."""
    if not os.path.exists(args.out):
        sys.exit(f"{args.out} 가 없습니다. --out 에 time 으로 만든 CSV 를 주세요.")
    sys.path.insert(0, HERE)
    import mip_time_report
    mip_time_report.report(args.out)


def cmd_size(args) -> None:
    rows = []
    insts = instances_for(args)
    for n, (name, bk, inst) in enumerate(insts):
        for mk in args.models.split(","):
            try:
                ns = build(mk, inst, args.K, args.threads, 10)
                r = {"instance": name, "bk": bk, "n_bk": inst.num_blocked(), "model": mk, "K": args.K if mk in ("C", "D") else 0}
                r.update(size_row(ns))
                rows.append(r)
                ns["model"].dispose()
            except Exception as exc:  # noqa: BLE001
                rows.append({"instance": name, "bk": bk, "model": mk, "error": str(exc)[:200]})
        print(f"[{n + 1}/{len(insts)}] {name}{' [' + bk + ']' if bk else ''}", flush=True)
        if (n + 1) % 10 == 0:
            write_rows(args.out, rows)
    write_rows(args.out, rows)


def cmd_time(args) -> None:
    rows = []
    insts = instances_for(args)
    ks = [None] if args.k == "all" else [int(v) for v in args.k.split(",")]
    hit_limit: set = set()
    # 이어 돌리기 (2026-12-02): --resume 이면 --out 에 이미 있는 행(끝까지 푼 것)은 다시 풀지 않는다.
    # --resume 없이 같은 --out 을 주면 예전 파일을 <이름>_prev_<시각>.csv 로 옮겨 두고 새로 시작한다 (덮어써서 잃지 않게).
    done: set = set()
    if os.path.exists(args.out):
        if args.resume:
            with open(args.out, encoding="utf-8-sig") as f:
                rows = [r for r in csv.DictReader(f) if r.get("status") in ("OPTIMAL", "TIME_LIMIT", "INFEASIBLE")]

            def other_limit(r) -> bool:
                """시간 제한이 지금과 달랐던 행: 제한에 걸린 시각이 다르거나, 지금 제한보다 오래 걸려 푼 것 → 지금 제한으로 다시 푼다."""
                try:
                    t = float(r.get("time_s") or 0)
                except ValueError:
                    return True
                return abs(t - args.time_limit) > 5 if r.get("status") == "TIME_LIMIT" else t > args.time_limit + 5
            redo = [r for r in rows if other_limit(r)]
            if redo:
                rows = [r for r in rows if not other_limit(r)]
                print(f"시간 제한이 달랐던 {len(redo)}건은 지금 제한({args.time_limit:g} s)으로 다시 풉니다.", flush=True)
            done = {(r.get("instance"), r.get("bk") or "", str(r.get("k")), str(r.get("start")), r.get("model")) for r in rows}
            hit_limit = {(r.get("instance"), r.get("bk") or "", int(float(r.get("start") or 0)), r.get("model")) for r in rows if r.get("status") == "TIME_LIMIT"}
            print(f"이어 돌리기: {args.out} 에 끝난 것 {len(rows)}건 → 건너뜀", flush=True)
        else:
            keep = os.path.splitext(args.out)[0] + time.strftime("_prev_%Y%m%d_%H%M%S") + ".csv"
            os.replace(args.out, keep)
            print(f"예전 결과를 {keep} 로 옮겼습니다 (이어 돌리려면 --resume).", flush=True)
    for n, (name, bk, inst) in enumerate(insts):
        nmax = max(n_main(inst.seq_sc), n_main(inst.seq_lc))
        for k in ks:
            if k is None:
                subs = [(0, inst)]
            else:
                if k > nmax:
                    continue
                # 구간 안에서 겹치지 않게 windows 개 시작점
                step = max(1, (nmax - k) // max(1, args.windows - 1)) if args.windows > 1 else 1
                starts = sorted({max(0, min(nmax - k, i * step)) for i in range(args.windows)})
                subs = [(st, truncate(inst, k, st)) for st in starts]
            for st, sub in subs:
                for mk in args.models.split(","):
                    if (name, bk, "all" if k is None else str(k), str(st), mk) in done:
                        continue
                    r = {"instance": name, "bk": bk, "n_bk": sub.num_blocked(), "k": "all" if k is None else k, "start": st, "model": mk,
                         "K": args.K if mk in ("C", "D") else 0}
                    if args.stop_after_limit and (name, bk, st, mk) in hit_limit:
                        r["status"] = "SKIPPED_AFTER_LIMIT"   # 더 작은 k 에서 이미 시간 제한 → 더 큰 k 는 생략
                        rows.append(r)
                        continue
                    try:
                        ns = build(mk, sub, args.K, args.threads, args.time_limit)
                        r.update(size_row(ns))
                        if args.fix_y:
                            r["fixed_y_pairs"] = fix_home_y(ns)
                        if args.solver == "highs":
                            r.update(solve_highs(ns, args.time_limit, args.threads))
                        else:
                            r.update(solve_gurobi(ns, args.time_limit, args.threads))
                        ns["model"].dispose()
                    except Exception as exc:  # noqa: BLE001
                        r["error"] = str(exc)[:200]
                    if r.get("status") == "TIME_LIMIT":
                        hit_limit.add((name, bk, st, mk))
                    rows.append(r)
                    print(json.dumps({k2: r.get(k2) for k2 in ("instance", "bk", "k", "start", "model", "n_tasks", "vars", "status", "time_s", "gap", "error")},
                                     ensure_ascii=False), flush=True)
                    write_rows(args.out, rows)
    write_rows(args.out, rows)
    print(f"\n결과 저장: {args.out} ({len(rows)}행)")
    cmd_report(args)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["size", "time", "report"], help="report = --out 의 CSV(time 결과)를 읽어 작업 수별 요약 표")
    ap.add_argument("--sets", default="real2026_3h")
    ap.add_argument("--bk", default="both", choices=["both", "bk", "main"],
                    help="크레인을 쓸 수 없는 시간 BK: both = BK 포함 · 본 작업만 둘 다 (기본), bk | main = 하나만. BK 가 없는 세트는 무시")
    ap.add_argument("--models", default="A0,A,B,C,D")
    ap.add_argument("--K", type=int, default=2, help="교환 범위 (C, D)")
    ap.add_argument("--k", default="4,8,12", help="크레인별 본 작업 수 (time). all = 자르지 않음")
    ap.add_argument("--windows", type=int, default=2, help="인스턴스마다 자를 구간 수 (time)")
    ap.add_argument("--time-limit", type=float, default=60.0)
    ap.add_argument("--threads", type=int, default=1)
    ap.add_argument("--solver", choices=["gurobi", "highs"], default="gurobi")
    ap.add_argument("--fix-y", action="store_true", help="리핸들-원래 크레인 본 작업 순서 y 를 상수로 고정 (축소 실험)")
    ap.add_argument("--stop-after-limit", action="store_true", help="시간 제한에 걸리면 같은 구간의 더 큰 k 는 생략")
    ap.add_argument("--resume", action="store_true", help="--out 에 이미 끝난 행은 건너뛰고 이어서 (time). 접속이 끊겨 멈췄을 때")
    ap.add_argument("--only", default="", help="쉼표로 구분한 인스턴스 파일 이름만")
    ap.add_argument("--limit", type=int, default=0, help="앞에서부터 인스턴스 몇 개만")
    ap.add_argument("--out", default=os.path.join(HERE, "out", "mip_bench.csv"))
    args = ap.parse_args()
    {"size": cmd_size, "time": cmd_time, "report": cmd_report}[args.cmd](args)


if __name__ == "__main__":
    main()
