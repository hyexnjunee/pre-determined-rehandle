"""
1시간 실험 세트 exp2026_1h 만들기 (2026-12-08)
=============================================

피드백: 5시간이 아니라 1시간짜리 인스턴스로 실험.
exp2026_3h 의 63개 구간마다 "실제 시작 시각이 구간 시작 뒤 1시간 안인 본 작업"만 남긴다 (make_scale_sets.cut 과 같은 자르기).

  python3 web/experiments/make_1h_sets.py                 # web/data/instance_sets/exp2026_1h/
  python3 web/experiments/make_1h_sets.py --minutes 60

자르는 규칙 (make_scale_sets.py 와 같음)
  - 두 크레인의 순서를 실제 시작 시각 순으로 합쳐, 시작이 --minutes 안인 본 작업까지 담는다 (크레인마다 원래 순서의 앞부분)
  - 리핸들은 본 작업에 딸려 그대로 따라온다. 사이의 BK 는 같이, 끝에 남은 BK 는 뺀다
  - 파라미터 · Block · 도착 시각 · 크레인 시작 위치는 원래 구간 그대로. 그룹(L1 ~ Q)도 원래 구간의 것
  - 실제 기록(meta.actual)은 뺀다

서버로:
  rsync -av --delete web/data/instance_sets/exp2026_1h hyeonjun@10.92.62.51:~/Pre-Determined_Rehandle/web/data/instance_sets/
  python3 web/experiments/bench_mip.py time --sets exp2026_1h --k all --bk main --models A,B,D --time-limit 300 --threads 16 \\
          --out web/experiments/out/mip_time_1h.csv
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.dirname(HERE)
sys.path.insert(0, WEB)
sys.path.insert(0, HERE)

from make_scale_sets import SEQS, cut   # noqa: E402

SET = "exp2026_1h"
SRC = "exp2026_3h"


def main():
    from app.instance_sets import stats
    from app.schema import Instance, validate
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", default=os.path.join(WEB, "data", "instance_sets", SRC))
    ap.add_argument("--out", default=os.path.join(WEB, "data", "instance_sets", SET))
    ap.add_argument("--minutes", type=float, default=60.0)
    a = ap.parse_args()
    lim = a.minutes * 60.0
    os.makedirs(a.out, exist_ok=True)
    rows = []
    for fn in sorted(os.listdir(a.src)):
        if not fn.endswith(".json") or fn == "index.json":
            continue
        with open(os.path.join(a.src, fn), encoding="utf-8") as f:
            base = json.load(f)
        m = base.get("meta") or {}
        tm = m.get("timing") or {}
        n = 0
        for k in SEQS:
            for x in base[k]:
                if x["type"] == "BK":
                    continue
                s = tm.get(x["id"], {}).get("s")
                s = float(x.get("a") or 0.0) if s is None else float(s)
                n += s < lim
        if n == 0:
            print(f"건너뜀 (1시간 안에 시작한 본 작업 없음): {fn}")
            continue
        d = cut(base, n)
        sc = d["meta"]["scale"]
        wid = m.get("wid")
        d["meta"].update({"set": "exp2026", "group": m.get("group"), "group_name": m.get("group_name"),
                          "time_window": lim, "length_h": round(lim / 3600.0, 2)})
        d["id"] = f"exp2026_{wid}_1h"
        d["name"] = f"[실험 {m.get('group')}] {wid} {m.get('block', '')} {m.get('day', '')} +1h"
        d["note"] = (f"1시간 실험 세트. {base['id']} 에서 실제 시작이 구간 시작 뒤 {a.minutes:g}분 안인 본 작업 {n}개 "
                     f"(SC {sc['n_sc']} · LC {sc['n_lc']}, 리핸들 {sc['rehandles']}개, BK {sc['n_bk']}개). 파라미터 · 도착 시각은 원래 구간 그대로.")
        inst = Instance.from_dict(d)
        v = validate(inst)
        if v["errors"]:
            sys.exit(f"{d['id']}: {v['errors']}")
        with open(os.path.join(a.out, d["id"] + ".json"), "w", encoding="utf-8") as f:
            json.dump(inst.to_dict(), f, ensure_ascii=False)
        win = m.get("window") or {}
        rows.append({"id": d["id"], "key": wid, "name": d["name"], "group": m.get("group"), "label": m.get("group_name"),
                     "desc": f"{m.get('block', '')} {m.get('day', '')} · {wid} 의 첫 1시간",
                     "date": m.get("day"), "time": str(win.get("start", ""))[11:16] if isinstance(win, dict) else "",
                     "block": m.get("block"), "seed": None, "rho_target": [None, None],
                     "base": wid, "n_main": n, "n_sc": sc["n_sc"], "n_lc": sc["n_lc"], "rehandles": sc["rehandles"], "n_bk": sc["n_bk"],
                     "jobs": inst.num_jobs(), **stats(inst)})
        print(f"{d['id']:22s} 본 작업 {n:3d} (SC {sc['n_sc']:2d} · LC {sc['n_lc']:2d})  리핸들 {sc['rehandles']:3d}  BK {sc['n_bk']:2d}")
    with open(os.path.join(a.out, "index.json"), "w", encoding="utf-8") as f:
        json.dump({"set": SET, "title": "지금 실험 · 1시간 (exp2026)",
                   "note": "exp2026_3h 의 63개 구간에서 실제 시작이 첫 1시간 안인 본 작업만 남긴 세트 (make_1h_sets.py).", "rows": rows},
                  f, ensure_ascii=False, indent=1)
    ns = sorted(r["n_main"] for r in rows); rs = sorted(r["rehandles"] for r in rows)
    print(f"{SET} {len(rows)}개 → {a.out}")
    print(f"본 작업 {ns[0]} ~ {ns[-1]} (중앙값 {ns[len(ns)//2]}), 리핸들 {rs[0]} ~ {rs[-1]} (중앙값 {rs[len(rs)//2]}), 리핸들 합 {sum(rs)}, 본 작업 합 {sum(ns)}")


if __name__ == "__main__":
    main()
