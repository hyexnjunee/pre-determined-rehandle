"""
MIP 계산 시간 결과 보고서 (2026-12-01)
=====================================

bench_mip.py time 이 남긴 CSV 를 읽어 "본 작업 수가 늘면 계산 시간이 어떻게 되고, 몇 개까지 최적해가 나오는가" 를 정리한다.
Gurobi 가 없어도 돈다 (CSV 만 읽음) → 서버에서 돌린 CSV 를 Mac 으로 가져와서 만들어도 된다.

    python3 web/experiments/mip_time_report.py web/experiments/out/mip_time_scale.csv
    python3 web/experiments/bench_mip.py report --out web/experiments/out/mip_time_scale.csv     # 같은 일

만드는 것 (CSV 옆에)
  <이름>_summary.csv   BK 모드 · 본 작업 수 N · 모델별: 구간 수, 최적 수, 시간 제한 수, 계산 시간 중앙값 · 평균 · 최대, 제한에 걸린 것의 평균 gap
  <이름>_report.html   ① 모델별로 최적해를 구한 본 작업 수 ② N 별 계산 시간 그림 ③ 구간 × N 표 (계산 시간 또는 gap) ④ 목적함수 값
화면에는 ① 과 요약 표를 찍는다. 돌리는 중인 CSV 로도 만들 수 있다 (그때까지 끝난 것만).

읽는 법
  - 본 작업 수 N = n_main − n_bk (n_main 은 BK 를 같이 센 값). scale2026 은 파일 이름의 n010 · n020 … 과 같다
  - 최적 = 시간 제한 안에 최적임이 증명됨 (status OPTIMAL). 제한 = 시간 제한에 걸림 (TIME_LIMIT): 그때의 해와 gap 이 남는다
  - 모델: A0 비교군(집계) · A 비교군 · B 협업 · C 교환만 · D 협업 + 교환

리핸들 수 기준 (2026-12-02)
  scale2026 결과에서 최적 여부는 본 작업 수보다 리핸들 수가 갈랐다 (이진 변수 x · y 가 리핸들에만 붙는다).
  → 어떤 CSV 든 "최적해를 구한 리핸들 수" · "리핸들 수별 최적 / 전체" · 리핸들 수별 계산 시간 그림을 같이 만든다.
  리핸들 수는 4개 폭으로 묶는다 (2~5 · 6~9 · 10~13 …: scale2026r 의 목표 R = 4, 8, 12 … 가 묶음의 가운데).
  scale2026r (파일 이름 …_r12) 은 구간 × 리핸들 목표 표로 보여 준다. <이름>_summary_rehandles.csv 도 남긴다.
  BK 가 없는 인스턴스는 BK 포함 · 본 작업만이 같은 문제라 bk 열이 비어 있다 → 있는 BK 모드에 넣어 센다.
"""

from __future__ import annotations

import csv
import html
import math
import os
import re
import statistics as st
import sys
import time

MODEL_ORDER = ["A0", "A", "B", "C", "D"]
MODEL_NAME = {"A0": "비교군 (집계)", "A": "비교군", "B": "협업", "C": "교환만", "D": "협업 + 교환"}


def _num(v):
    try:
        f = float(v)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def load(path: str) -> list[dict]:
    with open(path, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def normalize(rows: list[dict]) -> list[dict]:
    """CSV 행 → {bk, model, base, N, status, time, gap, obj, bound, vars, rh}. 풀지 않은 행(오류 · 생략)은 status 로 구분."""
    out = []
    for r in rows:
        name = str(r.get("instance") or "")
        stem = os.path.splitext(name.split("/")[-1])[0]
        m = re.match(r"^(?:[A-Za-z0-9]+_)?(.+)_n(\d+)$", stem)
        mr = re.match(r"^(?:[A-Za-z0-9]+_)?(.+)_r(\d+)$", stem)
        nm, nb = _num(r.get("n_main")), _num(r.get("n_bk")) or 0
        tgt = None
        if m:
            base, n = m.group(1), int(m.group(2))
        elif mr and nm is not None:                    # scale2026r: 리핸들 목표로 자른 것
            base, n, tgt = mr.group(1), int(nm - nb), int(mr.group(2))
        elif nm is not None:
            base, n = stem, int(nm - nb)
        else:
            continue
        status = r.get("status") or ("ERROR" if r.get("error") else "")
        out.append({"bk": r.get("bk") or "", "model": r.get("model") or "", "base": base, "N": n, "status": status,
                    "time": _num(r.get("time_s")), "gap": _num(r.get("gap")), "obj": _num(r.get("obj")), "bound": _num(r.get("bound")),
                    "vars": _num(r.get("vars")), "rh": _num(r.get("n_rh")), "tgt": tgt, "error": r.get("error") or ""})
    modes = sorted({r["bk"] for r in out if r["bk"]})
    if modes and any(not r["bk"] for r in out):        # BK 가 없는 인스턴스 → 있는 BK 모드마다 한 번씩
        out = [dict(r, bk=b) for r in out for b in ([r["bk"]] if r["bk"] else modes)]
    return out


RH_STEP = 4


def rh_bin(rh) -> int:
    """리핸들 수 → 묶음 번호. 0 = 0~1, 1 = 2~5, 2 = 6~9, 3 = 10~13 … (가운데가 4의 배수)."""
    return int((int(rh or 0) + RH_STEP // 2) // RH_STEP)


def rh_label(k: int) -> str:
    lo, hi = max(0, k * RH_STEP - RH_STEP // 2), k * RH_STEP + RH_STEP // 2 - 1
    return f"{lo}~{hi}"


def by_rehandles(rs: list[dict]) -> list[dict]:
    groups: dict = {}
    for r in rs:
        if r["time"] is not None and r["status"] in ("OPTIMAL", "TIME_LIMIT"):
            groups.setdefault((r["bk"], rh_bin(r["rh"]), r["model"]), []).append(r)
    order = {m: i for i, m in enumerate(MODEL_ORDER)}
    out = []
    for (bk, k, mk), g in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1], order.get(kv[0][2], 9))):
        lim = [r for r in g if r["status"] == "TIME_LIMIT"]
        gaps = [r["gap"] for r in lim if r["gap"] is not None]
        ts = [r["time"] for r in g]
        out.append({"bk": bk, "rehandles": rh_label(k), "bin": k, "model": mk, "instances": len(g),
                    "optimal": len(g) - len(lim), "time_limit": len(lim),
                    "time_median_s": round(st.median(ts), 2), "time_max_s": round(max(ts), 2),
                    "gap_mean_pct_at_limit": round(100 * st.mean(gaps), 1) if gaps else "",
                    "n_main_min": min(r["N"] for r in g), "n_main_max": max(r["N"] for r in g)})
    return out


def rh_frontier(rs: list[dict]) -> list[dict]:
    """BK 모드 · 모델별로 최적해를 구한 리핸들 수.
    all_upto = 리핸들이 그 수 이하인 인스턴스가 전부 최적인 가장 큰 수, first_limit = 시간 제한에 걸린 것 중 가장 적은 리핸들 수,
    opt_max = 최적까지 푼 것 중 가장 많은 리핸들 수 (이보다 많으면 전부 실패)."""
    out = []
    for bk in sorted({r["bk"] for r in rs}):
        for mk in models_of(rs):
            g = [r for r in rs if r["bk"] == bk and r["model"] == mk and r["status"] in ("OPTIMAL", "TIME_LIMIT")]
            if not g:
                continue
            lim = [int(r["rh"] or 0) for r in g if r["status"] == "TIME_LIMIT"]
            opt = [int(r["rh"] or 0) for r in g if r["status"] == "OPTIMAL"]
            first = min(lim) if lim else None
            below = [x for x in opt if first is None or x < first]
            out.append({"bk": bk, "model": mk, "all_upto": max(below) if below else None, "first_limit": first,
                        "opt_max": max(opt) if opt else None, "rh_max": max(int(r["rh"] or 0) for r in g),
                        "n_opt": len(opt), "n": len(g)})
    return out


def models_of(rs: list[dict]) -> list[str]:
    ms = {r["model"] for r in rs}
    return [m for m in MODEL_ORDER if m in ms] + sorted(ms - set(MODEL_ORDER))


def time_limit_of(rs: list[dict]) -> float | None:
    ts = [r["time"] for r in rs if r["status"] == "TIME_LIMIT" and r["time"]]
    return round(max(ts)) if ts else None


def summarize(rs: list[dict]) -> list[dict]:
    groups: dict = {}
    for r in rs:
        if r["time"] is not None and r["status"] in ("OPTIMAL", "TIME_LIMIT"):
            groups.setdefault((r["bk"], r["N"], r["model"]), []).append(r)
    order = {m: i for i, m in enumerate(MODEL_ORDER)}
    out = []
    for (bk, n, mk), g in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1], order.get(kv[0][2], 9))):
        ts = [r["time"] for r in g]
        lim = [r for r in g if r["status"] == "TIME_LIMIT"]
        gaps = [r["gap"] for r in lim if r["gap"] is not None]
        out.append({"bk": bk, "N": n, "model": mk, "instances": len(g),
                    "optimal": sum(1 for r in g if r["status"] == "OPTIMAL"), "time_limit": len(lim),
                    "time_median_s": round(st.median(ts), 2), "time_mean_s": round(st.mean(ts), 2), "time_max_s": round(max(ts), 2),
                    "gap_mean_pct_at_limit": round(100 * st.mean(gaps), 1) if gaps else "",
                    "rehandles_median": int(st.median([r["rh"] or 0 for r in g])),
                    "vars_median": int(st.median([r["vars"] or 0 for r in g]))})
    return out


def frontier(rs: list[dict]) -> list[dict]:
    """BK 모드 · 모델별로 최적해를 구한 본 작업 수.
    all_upto = 그 N 과 그보다 작은 N 의 모든 구간이 최적인 가장 큰 N, any_max = 한 구간이라도 최적인 가장 큰 N,
    first_limit = 시간 제한에 처음 걸린 N."""
    out = []
    for bk in sorted({r["bk"] for r in rs}):
        for mk in models_of(rs):
            g = [r for r in rs if r["bk"] == bk and r["model"] == mk and r["status"] in ("OPTIMAL", "TIME_LIMIT")]
            if not g:
                continue
            all_upto = 0
            for n in sorted({r["N"] for r in g}):
                if all(r["status"] == "OPTIMAL" for r in g if r["N"] == n):
                    all_upto = n
                else:
                    break
            opt = [r for r in g if r["status"] == "OPTIMAL"]
            lim = [r for r in g if r["status"] == "TIME_LIMIT"]
            out.append({"bk": bk, "model": mk, "all_upto": all_upto, "any_max": max((r["N"] for r in opt), default=0),
                        "first_limit": min((r["N"] for r in lim), default=None), "n_opt": len(opt), "n": len(g),
                        "n_max": max(r["N"] for r in g)})
    return out


def print_summary(rs: list[dict]) -> None:
    fr, sm = frontier(rs), summarize(rs)
    if not sm:
        print("요약할 행이 없습니다 (계산 시간이 있는 행이 없음).")
        return
    lim = time_limit_of(rs)
    for bk in sorted({r["bk"] for r in sm}):
        tag = f" · {bk}" if bk else ""
        print(f"\n== 최적해를 구한 본 작업 수{tag}{f' (시간 제한 {lim} s)' if lim else ''} ==")
        print(f"{'모델':<4} {'모두 최적 N≤':>10} {'하나라도 최적 N≤':>14} {'제한 처음 걸린 N':>14} {'최적/전체':>10}")
        for f in [x for x in fr if x["bk"] == bk]:
            print(f"{f['model']:<4} {f['all_upto'] or '–':>12} {f['any_max'] or '–':>16} {f['first_limit'] or '없음':>16} {f['n_opt']:>6}/{f['n']}")
        print(f"\n== 작업 수별 계산 시간{tag} ==")
        print(f"{'N':>4} {'모델':<4} {'구간':>4} {'최적':>4} {'제한':>4} {'중앙값 s':>9} {'최대 s':>9} {'gap %':>6} {'리핸들':>6} {'변수':>8}")
        last = None
        for r in [x for x in sm if x["bk"] == bk]:
            if last is not None and r["N"] != last:
                print()
            last = r["N"]
            print(f"{r['N']:>4} {r['model']:<4} {r['instances']:>4} {r['optimal']:>4} {r['time_limit']:>4} {r['time_median_s']:>9.2f} "
                  f"{r['time_max_s']:>9.2f} {str(r['gap_mean_pct_at_limit']):>6} {r['rehandles_median']:>6} {r['vars_median']:>8}")
    rf, br = rh_frontier(rs), by_rehandles(rs)
    for bk in sorted({r["bk"] for r in br}):
        tag = f" · {bk}" if bk else ""
        print(f"\n== 최적해를 구한 리핸들 수{tag} ==")
        print(f"{'모델':<4} {'전부 최적 ≤':>10} {'제한에 걸린 최소':>14} {'최적인 최대':>10} {'최적/전체':>10}")
        for f in [x for x in rf if x["bk"] == bk]:
            print(f"{f['model']:<4} {'–' if f['all_upto'] is None else f['all_upto']:>12} {'없음' if f['first_limit'] is None else f['first_limit']:>16} "
                  f"{'–' if f['opt_max'] is None else f['opt_max']:>12} {f['n_opt']:>6}/{f['n']}")
        print(f"\n== 리핸들 수별 계산 시간{tag} ==")
        print(f"{'리핸들':>7} {'모델':<4} {'구간':>4} {'최적':>4} {'제한':>4} {'중앙값 s':>9} {'최대 s':>9} {'gap %':>6} {'본 작업 N':>10}")
        last = None
        for r in [x for x in br if x["bk"] == bk]:
            if last is not None and r["bin"] != last:
                print()
            last = r["bin"]
            print(f"{r['rehandles']:>7} {r['model']:<4} {r['instances']:>4} {r['optimal']:>4} {r['time_limit']:>4} {r['time_median_s']:>9.2f} "
                  f"{r['time_max_s']:>9.2f} {str(r['gap_mean_pct_at_limit']):>6} {str(r['n_main_min']) + '~' + str(r['n_main_max']):>10}")
    print("\n구간 = 인스턴스 수, 최적 = 최적까지 푼 수, 제한 = 시간 제한에 걸린 수, gap % = 시간 제한에 걸린 것의 평균 gap, 리핸들 · 변수 = 중앙값")


# ---------------------------------------------------------------- HTML
CSS = """
:root{--page:#f9f9f7;--surface:#fcfcfb;--ink:#0b0b0b;--ink2:#52514e;--line:#e3e2dd;--grid:#ecebe6;--mark:#2a78d6;--limbg:#fdf1e7;--limink:#8a3d10;--optbg:#eef5fd}
@media (prefers-color-scheme:dark){:root{--page:#0d0d0d;--surface:#1a1a19;--ink:#f0efec;--ink2:#c3c2b7;--line:#34342f;--grid:#2a2a27;--mark:#3987e5;--limbg:#3a2415;--limink:#f3b58d;--optbg:#16263a}}
*{box-sizing:border-box}body{margin:0;background:var(--page);color:var(--ink);font:15px/1.6 -apple-system,"Pretendard","Apple SD Gothic Neo","Noto Sans KR",sans-serif}
main{max-width:1180px;margin:0 auto;padding:28px 16px 60px}h1{font-size:26px;margin:0 0 4px}h2{font-size:19px;margin:36px 0 6px}h3{font-size:15px;margin:0 0 6px}
p{margin:4px 0 12px;color:var(--ink2);max-width:78ch}.meta{color:var(--ink2);font-size:13.5px}
.card{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin:12px 0}
.scroll{overflow-x:auto}table{border-collapse:collapse;font-size:13.5px;width:100%}th,td{padding:6px 10px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}
th:first-child,td:first-child{text-align:left}th{color:var(--ink2);font-weight:600}td.big{font-size:17px;font-weight:650}
td.lim{background:var(--limbg);color:var(--limink)}td.opt{background:var(--optbg)}td.na{color:var(--ink2)}
.panels{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:12px}.panels .card{margin:0}
svg text{fill:var(--ink2);font-size:11px}svg .gl{stroke:var(--grid)}svg .ax{stroke:var(--ink2)}svg .med{stroke:var(--mark);stroke-width:2;fill:none}
svg .pt{fill:var(--mark);stroke:var(--surface);stroke-width:2}svg .pl{fill:var(--surface);stroke:var(--limink);stroke-width:2}svg .lim{stroke:var(--limink);stroke-dasharray:5 4}
svg .limt{fill:var(--limink)}.legend{display:flex;flex-wrap:wrap;gap:16px;font-size:13px;color:var(--ink2);margin:6px 0}
.legend i{display:inline-block;width:11px;height:11px;border-radius:50%;margin-right:6px;vertical-align:-1px}
nav a{margin-right:14px;color:var(--mark)}
"""


def _fmt_t(t: float) -> str:
    return f"{t:.2f}" if t < 10 else (f"{t:.1f}" if t < 100 else f"{t:.0f}")


def _chart(g: list[dict], ns: list[int], limit: float, mk: str) -> str:
    W, H, L, R, T, B = 320, 210, 44, 12, 16, 30
    lo, hi = 0.01, max(limit, 1.0)
    x = lambda n: L + (W - L - R) * ((n - ns[0]) / max(1, ns[-1] - ns[0]) if len(ns) > 1 else 0.5)
    y = lambda t: T + (H - T - B) * (1 - (math.log10(min(max(t, lo), hi)) - math.log10(lo)) / (math.log10(hi) - math.log10(lo)))
    out = []
    d = -2
    while 10 ** d <= hi:
        out.append(f'<line class="gl" x1="{L}" x2="{W - R}" y1="{y(10 ** d):.1f}" y2="{y(10 ** d):.1f}"/>'
                   f'<text x="{L - 6}" y="{y(10 ** d) + 4:.1f}" text-anchor="end">{10 ** d:g}</text>')
        d += 1
    out.append(f'<line class="lim" x1="{L}" x2="{W - R}" y1="{y(limit):.1f}" y2="{y(limit):.1f}"/>'
               f'<text class="limt" x="{W - R}" y="{y(limit) - 4:.1f}" text-anchor="end">시간 제한 {limit:g} s</text>')
    out.append(f'<line class="ax" x1="{L}" x2="{W - R}" y1="{H - B}" y2="{H - B}"/>')
    step = 1 if len(ns) <= 10 else 2
    for i, n in enumerate(ns):
        if i % step == 0 or n == ns[-1]:
            out.append(f'<text x="{x(n):.1f}" y="{H - B + 15}" text-anchor="middle">{n}</text>')
    out.append(f'<text x="{(L + W - R) / 2:.1f}" y="{H - 2}" text-anchor="middle">본 작업 수 N</text>')
    med = []
    for n in ns:
        ts = [limit if r["status"] == "TIME_LIMIT" else r["time"] for r in g if r["N"] == n]
        if ts:
            med.append((x(n), y(st.median(ts))))
    if len(med) > 1:
        out.append('<path class="med" d="M' + " L".join(f"{a:.1f} {b:.1f}" for a, b in med) + '"/>')
    for r in sorted(g, key=lambda r: r["status"] == "TIME_LIMIT"):
        lim_hit = r["status"] == "TIME_LIMIT"
        tip = (f"{r['base']} · N={r['N']} · " + (f"시간 제한, gap {100 * r['gap']:.1f}%" if lim_hit and r["gap"] is not None
               else "시간 제한, 해 없음" if lim_hit else f"최적 {_fmt_t(r['time'])} s"))
        out.append(f'<circle class="{"pl" if lim_hit else "pt"}" cx="{x(r["N"]):.1f}" cy="{y(limit if lim_hit else r["time"]):.1f}" r="4.5"><title>{html.escape(tip)}</title></circle>')
    return (f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="{html.escape(mk)} 모델의 본 작업 수별 계산 시간 (초, 로그 눈금)">'
            + "".join(out) + "</svg>")


def _chart_rh(g: list[dict], limit: float, mk: str) -> str:
    """리핸들 수(가로) × 계산 시간(세로, 로그). 점 = 인스턴스 하나, 선 = 묶음(4개 폭)의 중앙값."""
    W, H, L, R, T, B = 320, 210, 44, 12, 16, 30
    lo, hi = 0.01, max(limit, 1.0)
    xmax = max(4, max(int(r["rh"] or 0) for r in g))
    x = lambda v: L + (W - L - R) * v / xmax
    y = lambda t: T + (H - T - B) * (1 - (math.log10(min(max(t, lo), hi)) - math.log10(lo)) / (math.log10(hi) - math.log10(lo)))
    out = []
    d = -2
    while 10 ** d <= hi:
        out.append(f'<line class="gl" x1="{L}" x2="{W - R}" y1="{y(10 ** d):.1f}" y2="{y(10 ** d):.1f}"/>'
                   f'<text x="{L - 6}" y="{y(10 ** d) + 4:.1f}" text-anchor="end">{10 ** d:g}</text>')
        d += 1
    out.append(f'<line class="lim" x1="{L}" x2="{W - R}" y1="{y(limit):.1f}" y2="{y(limit):.1f}"/>'
               f'<text class="limt" x="{W - R}" y="{y(limit) - 4:.1f}" text-anchor="end">시간 제한 {limit:g} s</text>')
    out.append(f'<line class="ax" x1="{L}" x2="{W - R}" y1="{H - B}" y2="{H - B}"/>')
    step = 4 if xmax <= 40 else 8 if xmax <= 80 else 16
    for v in range(0, xmax + 1, step):
        out.append(f'<text x="{x(v):.1f}" y="{H - B + 15}" text-anchor="middle">{v}</text>')
    out.append(f'<text x="{(L + W - R) / 2:.1f}" y="{H - 2}" text-anchor="middle">리핸들 수</text>')
    med = []
    for k in sorted({rh_bin(r["rh"]) for r in g}):
        gg = [r for r in g if rh_bin(r["rh"]) == k]
        ts = [limit if r["status"] == "TIME_LIMIT" else r["time"] for r in gg]
        med.append((x(st.mean([int(r["rh"] or 0) for r in gg])), y(st.median(ts))))
    if len(med) > 1:
        out.append('<path class="med" d="M' + " L".join(f"{a:.1f} {b:.1f}" for a, b in med) + '"/>')
    for r in sorted(g, key=lambda r: r["status"] == "TIME_LIMIT"):
        lim_hit = r["status"] == "TIME_LIMIT"
        tip = (f"{r['base']} · 리핸들 {int(r['rh'] or 0)} · N={r['N']} · " + (f"시간 제한, gap {100 * r['gap']:.1f}%" if lim_hit and r["gap"] is not None
               else "시간 제한, 해 없음" if lim_hit else f"최적 {_fmt_t(r['time'])} s"))
        out.append(f'<circle class="{"pl" if lim_hit else "pt"}" cx="{x(int(r["rh"] or 0)):.1f}" cy="{y(limit if lim_hit else r["time"]):.1f}" r="4.5"><title>{html.escape(tip)}</title></circle>')
    return (f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="{html.escape(mk)} 모델의 리핸들 수별 계산 시간 (초, 로그 눈금)">'
            + "".join(out) + "</svg>")


def _rh_section(g: list[dict], ms: list[str], limit: float, name) -> str:
    solved = [r for r in g if r["status"] in ("OPTIMAL", "TIME_LIMIT") and r["time"] is not None]
    if not solved:
        return ""
    rf = {f["model"]: f for f in rh_frontier(g)}
    h = ['<div class="card"><h3>최적해를 구한 리핸들 수</h3><div class="scroll"><table><tr><th>모델</th><th>이 수 이하는 전부 최적</th>'
         '<th>시간 제한에 걸린 가장 적은 수</th><th>최적까지 푼 가장 많은 수</th><th>최적 / 푼 것</th></tr>']
    for m in ms:
        f = rf.get(m)
        if not f:
            continue
        h.append(f"<tr><td>{name(m)}</td><td class='big'>{'–' if f['all_upto'] is None else '리핸들 ≤ ' + str(f['all_upto'])}</td>"
                 f"<td>{'없음 (리핸들 ≤ %d 까지 모두 최적)' % f['rh_max'] if f['first_limit'] is None else f['first_limit']}</td>"
                 f"<td>{'–' if f['opt_max'] is None else f['opt_max']}</td><td>{f['n_opt']} / {f['n']}</td></tr>")
    h.append("</table></div><p style='margin-top:10px'>이진 변수(담당 x · 끼워 넣을 자리 y)는 리핸들에만 붙으므로 계산 시간은 본 작업 수보다 리핸들 수를 따른다. "
             "두 수 사이(걸린 가장 적은 수 ~ 푼 가장 많은 수)에서는 본 작업 수 등에 따라 갈린다.</p></div>")
    br = by_rehandles(g)
    bins = sorted({r["bin"] for r in br})
    cell = {(r["bin"], r["model"]): r for r in br}
    h.append('<div class="card"><h3>리핸들 수별: 최적 / 전체 <span class="meta">(아래 작은 글씨 = 계산 시간 중앙값, 초)</span></h3><div class="scroll"><table><tr><th>리핸들 수</th><th>본 작업 N</th>'
             + "".join(f"<th>{name(m)}</th>" for m in ms) + "</tr>")
    for k in bins:
        rr = [cell[(k, m)] for m in ms if (k, m) in cell]
        tds = []
        for m in ms:
            c = cell.get((k, m))
            if c is None:
                tds.append("<td class='na'></td>")
                continue
            cls = "opt" if c["time_limit"] == 0 else "lim" if c["optimal"] == 0 else ""
            tds.append(f"<td class='{cls}'><b>{c['optimal']} / {c['instances']}</b><br><span class='meta'>{_fmt_t(c['time_median_s'])}</span></td>")
        h.append(f"<tr><td>{rh_label(k)}</td><td>{min(r['n_main_min'] for r in rr)} ~ {max(r['n_main_max'] for r in rr)}</td>{''.join(tds)}</tr>")
    h.append("</table></div></div>")
    h.append('<h3 style="margin-top:22px">리핸들 수별 계산 시간 (초, 로그 눈금)</h3>'
             '<div class="legend"><span><i style="background:var(--mark)"></i>최적까지 풂 (점 = 인스턴스 하나)</span>'
             '<span><i style="background:var(--surface);border:2px solid var(--limink)"></i>시간 제한에 걸림</span><span>선 = 묶음(4개 폭)의 중앙값</span></div><div class="panels">')
    for m in ms:
        gm = [r for r in solved if r["model"] == m]
        if gm:
            h.append(f'<div class="card"><h3>{name(m)}</h3>{_chart_rh(gm, limit, m)}</div>')
    h.append("</div>")
    return "".join(h)


def _section(rs: list[dict], bk: str, limit: float) -> str:
    e = html.escape
    g = [r for r in rs if r["bk"] == bk]
    ms = models_of(g)
    solved = [r for r in g if r["status"] in ("OPTIMAL", "TIME_LIMIT") and r["time"] is not None]
    ns = sorted({r["N"] for r in solved})
    bases = sorted({r["base"] for r in g})
    fr = {f["model"]: f for f in frontier(g)}
    name = lambda m: f"{e(m)} <span class='meta'>{e(MODEL_NAME.get(m, ''))}</span>"
    h = [f'<h2 id="{e(bk or "all")}">{e(bk) if bk else "결과"}</h2>']
    by_r = any(r["tgt"] is not None for r in g)            # scale2026r: 리핸들 목표로 자른 세트
    if by_r:
        h.append(_rh_section(g, ms, limit, name))
    # ① 최적해를 구한 본 작업 수
    h.append('<div class="card"><h3>최적해를 구한 본 작업 수</h3><div class="scroll"><table><tr><th>모델</th><th>모든 구간이 최적인 N</th>'
             '<th>한 구간이라도 최적인 N</th><th>시간 제한에 처음 걸린 N</th><th>최적 / 푼 것</th></tr>')
    for m in ms:
        f = fr.get(m)
        if not f:
            continue
        first = str(f["first_limit"]) if f["first_limit"] else "없음 (N ≤ %d 까지 모두 최적)" % f["n_max"]
        h.append(f"<tr><td>{name(m)}</td><td class='big'>{'N ≤ ' + str(f['all_upto']) if f['all_upto'] else '–'}</td>"
                 f"<td>{'N ≤ ' + str(f['any_max']) if f['any_max'] else '–'}</td>"
                 f"<td>{first}</td><td>{f['n_opt']} / {f['n']}</td></tr>")
    h.append("</table></div><p style='margin-top:10px'>모든 구간이 최적인 N = 그 크기와 그보다 작은 크기의 인스턴스가 전부 시간 제한 안에 최적으로 풀린 가장 큰 본 작업 수.</p></div>")
    if not by_r:
        h.append(_rh_section(g, ms, limit, name))
    # ② 그림
    if ns and not by_r:
        h.append('<h3 style="margin-top:22px">본 작업 수별 계산 시간 (초, 로그 눈금)</h3>'
                 '<div class="legend"><span><i style="background:var(--mark)"></i>최적까지 풂 (점 = 구간 하나)</span>'
                 '<span><i style="background:var(--surface);border:2px solid var(--limink)"></i>시간 제한에 걸림</span><span>선 = 중앙값</span></div><div class="panels">')
        for m in ms:
            gm = [r for r in solved if r["model"] == m]
            if gm:
                h.append(f'<div class="card"><h3>{name(m)}</h3>{_chart(gm, ns, limit, m)}</div>')
        h.append("</div>")
    # ③ 구간 × N (scale2026r 은 구간 × 리핸들 목표)
    col = (lambda r: r["tgt"]) if by_r else (lambda r: r["N"])
    h.append('<h3 style="margin-top:22px">구간 × ' + ('리핸들 목표: 계산 시간 (초) 또는 시간 제한 때의 gap <span class="meta">(작은 글씨 = 실제 리핸들 수 · 본 작업 수)</span>' if by_r
             else '본 작업 수: 계산 시간 (초) 또는 시간 제한 때의 gap') + '</h3>')
    all_ns = sorted({col(r) for r in g if col(r) is not None})
    sub_ = (lambda r: f"<br><span class='meta'>r{int(r['rh'] or 0)} · N{r['N']}</span>") if by_r else (lambda r: "")
    for m in ms:
        cell = {(r["base"], col(r)): r for r in g if r["model"] == m}
        if not cell:
            continue
        h.append(f'<div class="card"><h3>{name(m)}</h3><div class="scroll"><table><tr><th>구간</th>' + "".join(f"<th>{'R≈' if by_r else 'N='}{n}</th>" for n in all_ns) + "</tr>")
        for b in bases:
            tds = []
            for n in all_ns:
                r = cell.get((b, n))
                if r is None:
                    tds.append("<td class='na'></td>")
                elif r["status"] == "OPTIMAL":
                    tds.append(f"<td class='opt' title='목적함수 {r['obj']}'>{_fmt_t(r['time'])}{sub_(r)}</td>")
                elif r["status"] == "TIME_LIMIT":
                    tds.append(f"<td class='lim' title='해 {r['obj']} · 하한 {r['bound']}'>{'gap ' + format(100 * r['gap'], '.1f') + '%' if r['gap'] is not None else '해 없음'}{sub_(r)}</td>")
                else:
                    tds.append(f"<td class='na' title='{e(r['error'])}'>{'생략' if 'SKIP' in r['status'] else '오류'}</td>")
            h.append(f"<tr><td>{e(b)}</td>{''.join(tds)}</tr>")
        h.append("</table></div></div>")
    # ④ 목적함수 값
    h.append('<details class="card"><summary><b>목적함수 값 (차량 대기 합, 초)</b> <span class="meta">* = 시간 제한에 걸려 최적임이 증명되지 않은 값</span></summary>'
             '<div class="scroll"><table><tr><th>구간</th><th>N</th><th>리핸들</th>' + "".join(f"<th>{e(m)}</th>" for m in ms) + "</tr>")
    for b in bases:
        for n in sorted({r["N"] for r in g}):
            rr = {r["model"]: r for r in g if r["base"] == b and r["N"] == n}
            if not rr:
                continue
            rh = max((r["rh"] or 0 for r in rr.values()), default=0)
            tds = "".join(f"<td>{'' if m not in rr or rr[m]['obj'] is None else format(rr[m]['obj'], ',.0f') + ('*' if rr[m]['status'] != 'OPTIMAL' else '')}</td>" for m in ms)
            h.append(f"<tr><td>{e(b)}</td><td>{n}</td><td>{int(rh)}</td>{tds}</tr>")
    h.append("</table></div></details>")
    return "".join(h)


def build_html(rs: list[dict], src: str) -> str:
    limit = time_limit_of(rs) or max((r["time"] or 0 for r in rs), default=1.0) or 1.0
    bks = sorted({r["bk"] for r in rs})
    n_solved = sum(1 for r in rs if r["status"] in ("OPTIMAL", "TIME_LIMIT"))
    lim_txt = f"시간 제한 {time_limit_of(rs)} s" if time_limit_of(rs) else "시간 제한에 걸린 것 없음"
    ttl = "리핸들 수별" if any(r["tgt"] is not None for r in rs) else "작업 수별"
    nav = "<nav>" + "".join(f'<a href="#{html.escape(b)}">{html.escape(b)}</a>' for b in bks if b) + "</nav>" if len(bks) > 1 else ""
    return (f'<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>MIP 계산 시간 · {ttl}</title><style>{CSS}</style></head><body><main>"
            f"<h1>MIP 계산 시간 · {ttl}</h1>"
            f'<div class="meta">{html.escape(os.path.basename(src))} · 푼 것 {n_solved}건 · {lim_txt} · 만든 때 {time.strftime("%Y-%m-%d %H:%M")}</div>'
            f"<p style='margin-top:10px'>본 작업 수 N 이 늘 때 MIP 를 푸는 시간과, 시간 제한 안에 최적해가 나오는 크기를 모델별로 정리했다. "
            f"모델: A0 비교군(집계) · A 비교군 · B 협업 · C 교환만 · D 협업 + 교환.</p>{nav}"
            + "".join(_section(rs, b, limit) for b in bks) + "</main></body></html>")


def report(path: str, quiet: bool = False) -> dict:
    rs = normalize(load(path))
    stem = os.path.splitext(path)[0]
    if not quiet:
        print(f"{path}: {len(rs)}행")
        print_summary(rs)
    out = {}
    sm = summarize(rs)
    if sm:
        out["summary"] = stem + "_summary.csv"
        with open(out["summary"], "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=list(sm[0].keys()))
            w.writeheader()
            w.writerows(sm)
        br = by_rehandles(rs)
        if br:
            out["summary_rehandles"] = stem + "_summary_rehandles.csv"
            with open(out["summary_rehandles"], "w", newline="", encoding="utf-8-sig") as f:
                w = csv.DictWriter(f, fieldnames=list(br[0].keys()))
                w.writeheader()
                w.writerows(br)
        out["html"] = stem + "_report.html"
        with open(out["html"], "w", encoding="utf-8") as f:
            f.write(build_html(rs, path))
        if not quiet:
            print(f"\n요약 표: {out['summary']}" + (f" · {out['summary_rehandles']}" if out.get("summary_rehandles") else "") + f"\n보고서: {out['html']}")
    return out


if __name__ == "__main__":
    if len(sys.argv) < 2 or not os.path.exists(sys.argv[1]):
        sys.exit("사용: python3 web/experiments/mip_time_report.py <bench_mip.py time 의 CSV>")
    report(sys.argv[1])
