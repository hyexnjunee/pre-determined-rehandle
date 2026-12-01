"""
MIP 계산 시간 측정용 세트 scale2026 만들기 (2026-12-01)
======================================================

질문: 본 작업 수가 늘면 MIP 를 푸는 시간이 얼마나 늘어나는가.

exp2026_5h 의 구간 몇 개를 골라 "시간 순으로 앞에서부터 본 작업 N개" 만 남긴 인스턴스를 만든다.
같은 구간을 N = 10, 20, … 으로 잘라 가므로 (작은 것이 큰 것에 포함됨) 구간마다 크기 곡선이 하나씩 나온다.

  python3 web/experiments/make_scale_sets.py                 # web/data/instance_sets/scale2026/
  python3 web/experiments/make_scale_sets.py --sizes 10,20,30,40 --bases L2_01,R_10

자르는 규칙
  - 두 크레인의 순서를 실제 시작 시각(meta.timing 의 s, BK 는 a) 순으로 합쳐 앞에서부터 본 작업 N개가 될 때까지 담는다
    → 크레인마다 원래 순서의 앞부분이 그대로 남는다. 그 사이의 BK(크레인을 쓸 수 없는 시간)도 같이 들어가고, 끝에 남은 BK 는 뺀다
  - 리핸들은 본 작업에 딸린 것이라 그대로 따라온다 (N 은 본 작업 수, 리핸들 수는 index.json 의 rh_ld · rh_go)
  - 파라미터(구간별 · 크레인별 집기 · 놓기), Block, 도착 시각은 원래 구간 그대로
  - 실제 기록(meta.actual)은 뺀다: 잘린 구간의 실제 대기와 비교하는 세트가 아니다

구간(--bases): 본 작업이 70개 이상이고 리핸들 밀도가 서로 다른 것
  L2_01 (본 작업 70 · 리핸들 73)  L3_04 (92 · 37)  L3_08 (78 · 34)  L1_07 (74 · 30)  R_10 (102 · 24)  Q_06 (85 · 16)

동원 파생 데이터라 GitHub 에 없다 (.gitignore). exp2026_5h 가 있는 Mac 에서 만들고 서버로:
  rsync -av --delete web/data/instance_sets/scale2026 hyeonjun@10.92.62.51:~/Pre-Determined_Rehandle/web/data/instance_sets/

계산 시간 재기 (서버)
  python3 web/experiments/bench_mip.py time --sets scale2026 --k all --models A0,A,B,C,D --time-limit 900 --threads 16 \\
          --out web/experiments/out/mip_time_scale.csv
  웹에서는 실행 ① 실험 세트 → "MIP 계산 시간 · 작업 수별" 에서 인스턴스를 골라 돌리면 모델별 계산 시간 · gap 이 결과에 남는다.
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.dirname(HERE)
sys.path.insert(0, WEB)

SET = "scale2026"
SRC = "exp2026_5h"
BASES = ["L2_01", "L3_04", "L3_08", "L1_07", "R_10", "Q_06"]
SIZES = [10, 20, 30, 40, 50, 60, 70, 80, 100]
SEQS = ("seq_sc", "seq_lc")


def n_main(d: dict) -> int:
    return sum(1 for k in SEQS for x in d[k] if x["type"] != "BK")


def cut(d: dict, n: int) -> dict:
    """인스턴스 dict 에서 시간 순으로 앞의 본 작업 n개만 남긴 새 dict. 크레인별로는 원래 순서의 앞부분."""
    tm = (d.get("meta") or {}).get("timing") or {}

    def key(x):
        s = tm.get(x["id"], {}).get("s") if x["type"] != "BK" else None
        return float(x.get("a") or 0.0) if s is None else float(s)

    pos = {k: 0 for k in SEQS}
    take = {k: [] for k in SEQS}
    got = 0
    while got < n:
        cands = [(key(d[k][pos[k]]), k) for k in SEQS if pos[k] < len(d[k])]
        if not cands:
            break
        _, k = min(cands)
        x = d[k][pos[k]]
        pos[k] += 1
        take[k].append(copy.deepcopy(x))
        got += x["type"] != "BK"
    for k in SEQS:                                   # 끝에 남은 BK 는 뺀다
        while take[k] and take[k][-1]["type"] == "BK":
            take[k].pop()
    out = {k: copy.deepcopy(v) for k, v in d.items() if k not in SEQS and k != "meta"}
    out.update(take)
    ids = {x["id"] for k in SEQS for x in take[k]}
    m = d.get("meta") or {}
    ends = [tm[i]["c"] for i in ids if i in tm and tm[i].get("c") is not None]
    ends += [float(x.get("a") or 0) + float(x.get("p") or 0) for k in SEQS for x in take[k]]
    T = max(600.0, math.ceil(max(ends) / 600.0) * 600.0)
    meta = {k: copy.deepcopy(m[k]) for k in ("source", "wid", "block", "cranes", "day", "window", "period", "params_by_crane", "timing_note") if k in m}
    meta.update({
        "set": SET, "group": f"N{got}", "group_name": f"본 작업 {got}개",
        "base": d["id"], "base_group": m.get("group"), "base_group_name": m.get("group_name"),
        "time_window": T, "length_h": round(T / 3600.0, 2),
        "timing": {i: copy.deepcopy(v) for i, v in tm.items() if i in ids},
        "btb_jobs": {i: v for i, v in (m.get("btb_jobs") or {}).items() if i in ids},
        "scale": {"n_main": got, "n_sc": sum(1 for x in take["seq_sc"] if x["type"] != "BK"),
                  "n_lc": sum(1 for x in take["seq_lc"] if x["type"] != "BK"),
                  "rehandles": sum(int(x.get("r_c") or 0) for k in SEQS for x in take[k] if x["type"] != "BK"),
                  "n_bk": sum(1 for k in SEQS for x in take[k] if x["type"] == "BK"),
                  "base_main": n_main(d)},
    })
    out["meta"] = meta
    return out


def main():
    from app.instance_sets import SETS, stats
    from app.schema import Instance, validate
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", default=os.path.join(WEB, "data", "instance_sets", SRC), help="잘라 올 세트 폴더 (기본 exp2026_5h)")
    ap.add_argument("--out", default=os.path.join(WEB, "data", "instance_sets", SET))
    ap.add_argument("--bases", default=",".join(BASES), help="구간 이름 (쉼표 구분)")
    ap.add_argument("--sizes", default=",".join(map(str, SIZES)), help="본 작업 수 (쉼표 구분). 구간의 본 작업 수보다 크면 건너뜀")
    a = ap.parse_args()
    if not os.path.isdir(a.src):
        sys.exit(f"{a.src} 가 없습니다. 먼저 make_record_sets.py build 로 exp2026_5h 를 만드세요.")
    sizes = sorted({int(x) for x in a.sizes.split(",") if x.strip()})
    os.makedirs(a.out, exist_ok=True)
    for f in os.listdir(a.out):                       # 예전에 만든 것은 지우고 다시
        if f.endswith(".json"):
            os.remove(os.path.join(a.out, f))
    rows = []
    for wid in [x.strip() for x in a.bases.split(",") if x.strip()]:
        path = os.path.join(a.src, f"exp2026_{wid}_5h.json")
        if not os.path.exists(path):
            print(f"건너뜀: {path} 없음")
            continue
        with open(path, encoding="utf-8") as f:
            base = json.load(f)
        total = n_main(base)
        m = base.get("meta") or {}
        for n in sizes:
            if n > total:
                continue
            d = cut(base, n)
            sc = d["meta"]["scale"]
            d["id"] = f"{SET}_{wid}_n{n:03d}"
            d["name"] = f"[크기 N={n}] {wid} {m.get('block', '')} {m.get('day', '')}"
            d["note"] = (f"MIP 계산 시간 측정용. {base['id']} 에서 시간 순으로 앞의 본 작업 {n}개만 남김 "
                         f"(SC {sc['n_sc']} · LC {sc['n_lc']}, 리핸들 {sc['rehandles']}개, BK {sc['n_bk']}개). "
                         f"파라미터 · 도착 시각은 원래 구간 그대로. 실제 기록과 비교하는 세트가 아님.")
            inst = Instance.from_dict(d)
            v = validate(inst)
            if v["errors"]:
                sys.exit(f"{d['id']}: {v['errors']}")
            with open(os.path.join(a.out, d["id"] + ".json"), "w", encoding="utf-8") as f:
                json.dump(inst.to_dict(), f, ensure_ascii=False)
            win = (m.get("window") or {})
            rows.append({"id": d["id"], "key": f"{wid} · N={n}", "name": d["name"], "group": f"N{n}",
                         "label": f"본 작업 {n}개", "desc": f"{m.get('block', '')} {m.get('day', '')} · {wid} 의 앞 {n}개",
                         "date": m.get("day"), "time": str(win.get("start", ""))[11:16] if isinstance(win, dict) else "",
                         "block": m.get("block"), "seed": None, "rho_target": [None, None],
                         "base": wid, "n_main": n, "rehandles": sc["rehandles"], "n_bk": sc["n_bk"],
                         "jobs": inst.num_jobs(), **stats(inst)})
            print(f"{d['id']:28s} 본 작업 {n:3d} (SC {sc['n_sc']:2d} · LC {sc['n_lc']:2d})  리핸들 {sc['rehandles']:3d}  BK {sc['n_bk']:2d}  "
                  f"길이 {d['meta']['length_h']:.1f}h")
    rows.sort(key=lambda r: (r["n_main"], r["base"]))
    with open(os.path.join(a.out, "index.json"), "w", encoding="utf-8") as f:
        json.dump({"set": SET, "title": SETS[SET]["title"], "note": SETS[SET]["note"], "rows": rows}, f, ensure_ascii=False, indent=1)
    print(f"{SET} {len(rows)}개 → {a.out}")


if __name__ == "__main__":
    main()
