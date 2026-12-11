"""
ver2 MIP 실험 실행기 (2026-12-10)
=================================
인스턴스 세트 × (협업 없음 / 있음) × 순서 규칙 (고정 / 이웃 1칸 / 유형 기준) × 사전 정보 H 를 풀어 CSV 로 남긴다.
이미 푼 (인스턴스, 설정) 은 건너뛴다 → 중간에 끊겨도 같은 명령으로 이어서 돈다.

예)  python experiments/run_mip.py --set data/syn1h --out results/syn1h_main.csv --workers 4 --threads 4
     python experiments/run_mip.py --set data/syn1h --out results/syn1h_m.csv --rules type --m 1,2,3 --H 1200
옵션
  --assist 0,1            협업 없음 / 있음
  --rules fixed,adjacent,type
  --H 0,600,1200,1800     적하 리핸들 사전 정보 (초). 0 = 사전 정보 없음 (비교군 하나는 협업 없음 · 순서 고정 · H 0)
  --home-rh-fixed --lex   예전 가정으로 돌릴 때만 (2026-12-10 결과와 같은 설정)
  --m 2                   추월 상한 (여러 개면 쉼표, none = 없음). 고정 규칙에는 적용 안 됨
  --obj makespan          또는 truck_wait
  --time-limit 300 --lex-time-limit 60 --threads 4 --workers 1 --limit N --only 글자
"""
from __future__ import annotations
import argparse, csv, glob, itertools, json, os, sys, time
from concurrent.futures import ProcessPoolExecutor, as_completed
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

COLS = ["id", "scenario", "rh_level", "seed", "assist", "rule", "m", "H", "obj", "home_rh_fixed", "lex", "status", "lex_status", "makespan", "bound", "gap",
        "makespan_sc", "makespan_lc", "truck_wait", "truck_wait_max", "empty_travel", "n_main", "n_rh", "n_assist", "n_swaps",
        "swaps_by_type", "max_overtaken", "swap_pairs", "n_vars", "n_bin", "n_cons", "time_main", "time_lex", "time_total", "verify"]


def one(path, cfg, A):
    from model.mip_v2 import solve, verify
    inst = json.load(open(path, encoding="utf8")); meta = inst.get("meta", {})
    # 비교군(사전 정보 없음) = 협업 없음 · 순서 고정 · H 0: 리핸들을 그 작업 직전에만 한다 (원래 일정 그대로)
    as_is = (not cfg["assist"]) and cfg["rule"] == "fixed" and float(cfg["H"]) == 0.0
    o = dict(allow_assist=bool(cfg["assist"]), order_rule=cfg["rule"], window=1,
             overtake_max=(None if cfg["rule"] == "fixed" or cfg["m"] is None else cfg["m"]),
             ld_lookahead=cfg["H"], obj=A["obj"], time_limit=A["time_limit"], lex_time_limit=A["lex_time_limit"], threads=A["threads"],
             home_rh_fixed=(A["home_rh_fixed"] or as_is), lex=A["lex"])
    row = dict(id=inst["id"], scenario=meta.get("scenario", ""), rh_level=meta.get("rh_level", ""), seed=meta.get("seed", ""),
               assist=int(cfg["assist"]), rule=cfg["rule"], m=("" if o["overtake_max"] is None else o["overtake_max"]), H=cfg["H"], obj=A["obj"], home_rh_fixed=int(A["home_rh_fixed"] or as_is), lex=int(A["lex"]))
    try:
        res = solve(inst, **o)
        if "schedule" in res:
            err = verify(inst, res, **o); row["verify"] = "ok" if not err else "; ".join(err[:3])
        for k in COLS:
            if k in res and k not in row: row[k] = (json.dumps(res[k], ensure_ascii=False) if isinstance(res[k], dict) else
                                                    round(res[k], 4) if isinstance(res[k], float) else res[k])
    except Exception as e:                                   # 크기 제한 라이선스 등
        row["status"] = "ERROR: " + str(e)[:120]
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--assist", default="0,1"); ap.add_argument("--rules", default="fixed,adjacent,type")
    ap.add_argument("--H", default="0,600,1200,1800"); ap.add_argument("--m", default="2")
    ap.add_argument("--home-rh-fixed", action="store_true", help="담당 크레인의 리핸들을 그 본 작업 직전에만 (예전 가정). 기본은 미리 할 수 있음")
    ap.add_argument("--lex", action="store_true", help="makespan 을 지키며 바꾼 쌍 · 지원 수를 줄이는 2단계 (예전 방식). 기본은 makespan 만")
    ap.add_argument("--obj", default="makespan")
    ap.add_argument("--time-limit", type=float, default=300); ap.add_argument("--lex-time-limit", type=float, default=60)
    ap.add_argument("--threads", type=int, default=4); ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--limit", type=int, default=0); ap.add_argument("--only", default="")
    a = ap.parse_args()
    files = sorted(f for f in glob.glob(os.path.join(a.set, "*.json")) if not f.endswith("index.json") and a.only in os.path.basename(f))
    if a.limit: files = files[:a.limit]
    ms = [None if x.strip().lower() == "none" else int(x) for x in a.m.split(",")]
    cfgs = []
    for assist, rule, H in itertools.product([int(x) for x in a.assist.split(",")], a.rules.split(","), [float(x) for x in a.H.split(",")]):
        for m in ([None] if rule == "fixed" else ms): cfgs.append(dict(assist=assist, rule=rule, H=H, m=m))
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    key = lambda r: (r["id"], str(r["assist"]), r["rule"], str(r["m"]), str(float(r["H"])), r["obj"])
    done = set()
    if os.path.exists(a.out):
        with open(a.out, encoding="utf8") as f: done = {key(r) for r in csv.DictReader(f) if not str(r.get("status", "")).startswith("ERROR")}
    jobs = []
    for f in files:
        iid = os.path.basename(f)[:-5]
        for c in cfgs:
            k = (iid, str(c["assist"]), c["rule"], "" if (c["rule"] == "fixed" or c["m"] is None) else str(c["m"]), str(float(c["H"])), a.obj)
            if k not in done: jobs.append((f, c))
    print(f"인스턴스 {len(files)} × 설정 {len(cfgs)} = {len(files) * len(cfgs)}, 남은 것 {len(jobs)}", flush=True)
    A = dict(obj=a.obj, time_limit=a.time_limit, lex_time_limit=a.lex_time_limit, threads=a.threads, home_rh_fixed=a.home_rh_fixed, lex=a.lex)
    new = not os.path.exists(a.out); t0 = time.time(); n = 0
    with open(a.out, "a", newline="", encoding="utf8") as fp:
        w = csv.DictWriter(fp, fieldnames=COLS, extrasaction="ignore")
        if new: w.writeheader()
        def put(row):
            nonlocal n
            w.writerow(row); fp.flush(); n += 1
            print(f"[{n}/{len(jobs)} {time.time() - t0:6.0f}s] {row['id']} 협업{row['assist']} {row['rule']} m{row['m']} H{int(row['H'])}: "
                  f"{row.get('status')} makespan {row.get('makespan')} 교환 {row.get('n_swaps')} 지원 {row.get('n_assist')} ({row.get('time_total')}s) {row.get('verify', '')}", flush=True)
        if a.workers <= 1:
            for f, c in jobs: put(one(f, c, A))
        else:
            with ProcessPoolExecutor(a.workers) as ex:
                for fu in as_completed([ex.submit(one, f, c, A) for f, c in jobs]): put(fu.result())


if __name__ == "__main__":
    main()
