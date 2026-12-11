"""
ver2 실험용 합성 인스턴스 생성 (2026-12-10)
==========================================

요인
- 혼잡도 rho = (작업 하나에 드는 평균 크레인 시간) ÷ (차량 도착 간격). 크레인별로 따로 준다.
    calm 0.7 / 0.7, mid 1.0 / 1.0 (둘 다 보통), sea 1.3 / 0.7 (해측만 바쁨), land 0.7 / 1.3 (육측만 바쁨), busy 1.3 / 1.3
- 리핸들 수준: real (반출 52 %, 적하 3.5 %) / ldhigh (반출 52 %, 적하 30 %) / ldmain (적하 52 %, 반출 3.5 %: 적하가 대부분) / both (둘 다 52 %)
- 시드

고정
- 길이 1시간 (도착 시각 < 3600초인 작업만), 85 Bay, 주행 2.1초/Bay, 픽업 58, 드롭 92, 리핸들 111 (같은 Bay) · 118 (다른 Bay 집기+놓기)
- 유형: 적하:양하 = 반입:반출 = 1:1, 같은 유형이 이어질 확률 0.73 (실제 3시간 63구간의 값)
- 주어진 순서 = 차량 도착 순서 (도착 간격은 지수분포)
- Bay 위치: 실제 63구간의 유형별 분위수 (양하 · 적하는 바다 쪽, 반입 · 반출은 육지 쪽)
- 리핸들 개수 분포: ver1 생성기의 데이터 분포. 목적지: 85 % 는 다른 Bay (±1 ~ 16, 중앙값 8), 15 % 는 같은 Bay

사용: python make_data.py [--out ../data/syn1h] [--seeds 5] [--hours 1] [--scen calm,sea,land,busy]
      3시간 세트: python make_data.py --hours 3 --out ../data/syn3h --scen calm,mid,sea,land,busy
"""
from __future__ import annotations

import argparse, json, os, random

N_BAY = 85
PARAMS = {"t_hat": 2.1, "pick": 58, "drop": 92, "safety_margin": 3, "rh_inplace": 111, "rh_handle": 118, "default_ready": 0}
SCEN = {"calm": (0.7, 0.7), "mid": (1.0, 1.0), "sea": (1.3, 0.7), "land": (0.7, 1.3), "busy": (1.3, 1.3)}
RH = {"real": {"GO": 0.52, "LD": 0.035}, "ldhigh": {"GO": 0.52, "LD": 0.30},
      "ldmain": {"GO": 0.035, "LD": 0.52},      # real 을 뒤집은 것: 적하 리핸들이 대부분
      "both": {"GO": 0.52, "LD": 0.52}}          # 양쪽 다 많음
# 리핸들 개수 분포를 어느 유형 것으로 쓰나 (없으면 자기 유형). ldmain · both 의 적하는 반출의 분포 (평균 2.3개) 를 쓴다
RH_CNT_OF = {"ldmain": {"LD": "GO", "GO": "LD"}, "both": {"LD": "GO"}}
RH_COUNT = {"GO": {1: 1930, 2: 1526, 3: 1009, 4: 731, 5: 421}, "LD": {1: 969, 2: 223, 3: 107, 4: 50, 5: 21}}
# 실제 3시간 63구간: bay / n_bay 의 분위수 (0, 10, 25, 50, 75, 90, 100 %)
BAY_Q = {"DS": (0.01, 0.06, 0.11, 0.31, 0.58, 0.77, 1.0), "LD": (0.01, 0.02, 0.07, 0.17, 0.32, 0.49, 1.0),
         "GI": (0.01, 0.18, 0.31, 0.55, 0.74, 0.82, 1.0), "GO": (0.01, 0.35, 0.47, 0.64, 0.80, 0.91, 1.0)}
Q_P = (0.0, 0.10, 0.25, 0.50, 0.75, 0.90, 1.0)
P_STAY = 0.73


def _bay(rng, typ):
    u = rng.random(); q = BAY_Q[typ]
    for k in range(len(Q_P) - 1):
        if u <= Q_P[k + 1]:
            f = q[k] + (q[k + 1] - q[k]) * (u - Q_P[k]) / (Q_P[k + 1] - Q_P[k]); break
    return min(N_BAY, max(1, round(f * N_BAY)))


def _rh(rng, typ, bay, prob, cnt_of=None):
    if typ not in ("LD", "GO") or rng.random() >= prob: return 0, None
    d = RH_COUNT[(cnt_of or {}).get(typ, typ)]; n = rng.choices(list(d), weights=list(d.values()))[0]
    dests = []
    for _ in range(n):
        if rng.random() < 0.85:
            step = max(1, min(16, round(rng.triangular(1, 16, 8)))) * rng.choice((-1, 1))
            t = bay + step
            if not 1 <= t <= N_BAY: t = bay - step
            dests.append(min(N_BAY, max(1, t)))
        else:
            dests.append(bay)
    return n, dests


def _crane_jobs(rng, types, tp, rho, rh_prob, horizon, pool=120, cnt_of=None):
    """한 크레인의 작업열. tp = 그 크레인의 TP 위치 (0 또는 N_BAY + 1)."""
    t_hat, pick, drop = PARAMS["t_hat"], PARAMS["pick"], PARAMS["drop"]
    seq, typ = [], rng.choice(types)
    for _ in range(pool):
        if seq and rng.random() >= P_STAY: typ = types[1 - types.index(typ)]
        bay = _bay(rng, typ); rc, dests = _rh(rng, typ, bay, rh_prob.get(typ, 0.0), cnt_of)
        seq.append({"type": typ, "bay": bay, "r_c": rc, "rh_d": dests})
    # 작업 하나에 드는 평균 크레인 시간 = 본 작업 + 리핸들 + 주어진 순서에서의 빈 주행
    work = 0.0; pos = tp
    for j in seq:
        o, d = (j["bay"], tp) if j["type"] in ("LD", "GO") else (tp, j["bay"])
        work += t_hat * abs(pos - o) + t_hat * abs(o - d) + pick + drop
        for dd in (j["rh_d"] or []):
            work += PARAMS["rh_inplace"] if dd == j["bay"] else t_hat * abs(dd - j["bay"]) + PARAMS["rh_handle"]
        pos = d
    cycle = work / len(seq); gap = cycle / rho
    out, t, cnt = [], 0.0, {}
    for k, j in enumerate(seq):
        if k: t += rng.expovariate(1.0 / gap)
        if t >= horizon: break
        cnt[j["type"]] = cnt.get(j["type"], 0) + 1
        out.append({"id": f"{j['type']}_{cnt[j['type']]}", "type": j["type"], "bay": j["bay"], "r_c": j["r_c"],
                    "rh_d": j["rh_d"], "a": round(t, 1)})
    return out, cycle, gap


def make(scen, rh, seed, hours=1.0):
    rng = random.Random(f"{scen}-{rh}-{seed}")
    rs, rl = SCEN[scen]; horizon = 3600.0 * hours
    pool = 120 if hours <= 1 else int(140 * hours)      # 1시간 세트는 예전과 같은 값이 나오도록 120 고정
    co = RH_CNT_OF.get(rh)
    sc, c_sc, g_sc = _crane_jobs(rng, ("LD", "DS"), 0, rs, RH[rh], horizon, pool, co)
    lc, c_lc, g_lc = _crane_jobs(rng, ("GO", "GI"), N_BAY + 1, rl, RH[rh], horizon, pool, co)
    wid = f"{scen}_{rh}_{seed:02d}"
    same = lambda s: sum(1 for a, b in zip(s, s[1:]) if a["type"] == b["type"]) / max(1, len(s) - 1)
    return {
        "id": f"syn{int(hours)}h_{wid}", "name": f"[합성 {int(hours)}h] {scen} · {rh} · seed {seed}",
        "block": {"n_bay": N_BAY, "sc_init": 0, "lc_init": N_BAY + 1, "sc_ready": 0.0, "lc_ready": 0.0},
        "params": dict(PARAMS), "seq_sc": sc, "seq_lc": lc,
        "note": "ver2 합성 인스턴스 (experiments/make_data.py). 주어진 순서 = 차량 도착 순서.",
        "meta": {"set": f"syn{int(hours)}h", "wid": wid, "scenario": scen, "rho_sc": rs, "rho_lc": rl, "rh_level": rh, "seed": seed,
                 "hours": hours, "time_window": horizon, "n_sc": len(sc), "n_lc": len(lc),
                 "n_rh_sc": sum(j["r_c"] for j in sc), "n_rh_lc": sum(j["r_c"] for j in lc),
                 "cycle_sc": round(c_sc, 1), "cycle_lc": round(c_lc, 1), "gap_sc": round(g_sc, 1), "gap_lc": round(g_lc, 1),
                 "same_type_sc": round(same(sc), 3), "same_type_lc": round(same(lc), 3)},
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "syn1h"))
    ap.add_argument("--seeds", type=int, default=5)
    ap.add_argument("--hours", type=float, default=1.0)
    ap.add_argument("--rh", default="real,ldhigh,ldmain,both", help="리핸들 수준 (쉼표)")
    ap.add_argument("--scen", default="calm,sea,land,busy", help="혼잡도 시나리오 (쉼표). mid = 둘 다 보통 1.0 / 1.0")
    A = ap.parse_args()
    os.makedirs(A.out, exist_ok=True)
    index = []
    scens = [s for s in A.scen.split(",") if s]
    for scen in scens:
        for rh in [x for x in A.rh.split(",") if x]:
            for seed in range(1, A.seeds + 1):
                inst = make(scen, rh, seed, A.hours)
                with open(os.path.join(A.out, inst["id"] + ".json"), "w", encoding="utf8") as f:
                    json.dump(inst, f, ensure_ascii=False, indent=1)
                index.append({"id": inst["id"], **inst["meta"]})
    with open(os.path.join(A.out, "index.json"), "w", encoding="utf8") as f:
        json.dump(index, f, ensure_ascii=False, indent=1)
    print(f"{len(index)}개 → {os.path.abspath(A.out)}")
    for scen in scens:
        rows = [r for r in index if r["scenario"] == scen]
        avg = lambda k: sum(r[k] for r in rows) / len(rows)
        print(f"  {scen:5s} 본 작업 SC {avg('n_sc'):.1f} · LC {avg('n_lc'):.1f} | 리핸들 SC {avg('n_rh_sc'):.1f} · LC {avg('n_rh_lc'):.1f} | 도착 간격 SC {avg('gap_sc'):.0f}초 · LC {avg('gap_lc'):.0f}초")


if __name__ == "__main__":
    main()
