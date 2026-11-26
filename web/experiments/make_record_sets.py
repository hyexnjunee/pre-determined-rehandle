"""
실험 세트 exp2026 만들기 — 작업 레코드(analysis/job_records)에서 (2026-11-26)
============================================================================

연구 주제(바쁜 달에 못 한 적하 사전 작업을 LC 가 대신)에 맞춰 **바쁜 달 2026-07 ~ 09** 에서 구간을 고르고,
**한가한 달 2026-04 ~ 05** 를 대조로 둔다. 작업마다 요청 q · 실제 도착 a · 작업 공개 r · 도착 확정 a_known 을
meta.timing 에 함께 저장해 정보 조건 S0 · S1 · S2 를 모두 이 세트로 돌릴 수 있게 한다
(S2 를 읽는 롤링 코드는 아직 — docs/experiment_mip_spec.html 2.4 ③).

    python3 web/experiments/make_record_sets.py all          # Mac (작업 레코드가 있는 곳)
    단계별: load → load_btb → windows → select → build → build_u  (앞 단계 결과는 analysis/exp_sets_2026/ 에 남음)

두 가지 판 (같은 63구간, 짝 비교)
  exp2026    본 작업 + 그 리핸들만 (모형 밖 크레인 이동은 빠짐 → 크레인 여유가 실제보다 큼)
  exp2026u   + 크레인을 쓸 수 없는 시간 BK (2026-11-26): 구간 안에서 그 크레인이 한 모형 밖 이동 —
             본 작업에 안 붙은 AH · RH, BTB(MO · MI), 반대쪽 크레인의 본 작업 — 을 실제 기록대로 넣음.
             정해진 순서의 실제 자리(시작 시각 순), 실제 시작 이후, 실제 처리시간, 트럭 대기 없음 (schema.py 의 BK)

산출
  analysis/exp_sets_2026/   cache/ (중간 pkl) · windows.csv (블록 × 3시간 구간 지표) · selected.csv · summary.csv
  web/data/instance_sets/exp2026_3h · exp2026_5h · exp2026u_3h · exp2026u_5h/   인스턴스 JSON + index.json  (웹 '실험 세트' 지금 실험 탭)

동원 파생 데이터라 GitHub 에 없다 (.gitignore). 서버로:
  rsync -av web/data/instance_sets/exp2026_3h web/data/instance_sets/exp2026_5h \\
        web/data/instance_sets/exp2026u_3h web/data/instance_sets/exp2026u_5h \\
        hyeonjun@10.92.62.51:~/Pre-Determined_Rehandle/web/data/instance_sets/

인스턴스 규칙 (docs/experiment_mip_spec.html 1절 · web/app/realdata.py 와 같은 틀)
  - 블록 하나 · 구간 [t0, t0+L) 에 크레인이 시작한 본 작업. SC = 홀수호기 DS · LD, LC = 짝수호기 GI · GO, s_start 순서 = 정해진 순서
  - 준비 a: AGV = 실제 도착 a_arrival, 트럭 = 요청 q_request (트럭 도착은 기록에 없음). 연결이 안 된 작업은 q → s 순으로 대신 (보고서에 개수)
  - 리핸들: 개수 = rh_cnt, 내려놓는 bay = 연결된 AH 의 to_bay (rh_chain_match 인 것), 아니면 제자리
  - 크레인 시작 위치 · 준비 시각: 구간 시작 전 마지막 이동(본 작업 · AH)의 도착 bay · 끝 시각 (CRANE_READY)
  - meta.actual: 같은 정의의 실제 대기 Σ(c − a) (모형 목적과 같은 기준) + Σ(c − q) (요청 → 서비스 종료, 논문 지표)
  - meta.timing[작업] = {q, a, r, a_known, s, c} — 구간 시작 기준 초 (음수 = 구간 전)
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
from collections import Counter

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.dirname(HERE)
ROOT = os.path.dirname(WEB)
sys.path.insert(0, WEB)

from app.schema import Block, Instance, Job, Params      # noqa: E402
from app.realdata import REAL_PARAMS, DEFAULT_SAFETY_MARGIN  # noqa: E402

REC = os.path.join(ROOT, "analysis", "job_records")
ARMG = os.path.join(os.path.dirname(ROOT), "Dongwon_Data", "20261027 Parquet", "20261027", "parquet", "TOSWAS", "WAS_ARMG_CAPA")
WORK = os.path.join(ROOT, "analysis", "exp_sets_2026")
CACHE = os.path.join(WORK, "cache")
OUT = os.path.join(WEB, "data", "instance_sets")

LOAD_FROM, LOAD_TO = "2026-03-30", "2026-09-30"
PERIODS = {"busy": ("2026-07-01", "2026-09-29"), "quiet": ("2026-04-01", "2026-06-01")}
H = 3600.0
SEED = 2026

GROUPS = [
    # 코드, 이름, 기간, 개수
    ("L1", "목표 · 적하 밀림 + LC 여유", "busy", 10),
    ("L2", "목표 · 적하 리핸들 집중", "busy", 10),
    ("L3", "대조 · 둘 다 바쁨", "busy", 10),
    ("L4", "대조 · 평상시", "busy", 10),
    ("R", "대표 · 바쁜 달 무작위", "busy", 12),
    ("Q", "대조 · 한가한 달 (2026-04 ~ 05)", "quiet", 12),
]
GROUP_NAME = {g: n for g, n, _, _ in GROUPS}
MAX_MAIN_3H = 70           # 정적 MIP 가 다룰 수 있는 크기 (real2026 3시간 최대 68)
MAX_INVALID_SHARE = 0.10   # 5시간 범위 안 검증 표본이 아닌 본 작업 비율 상한 (연결이 안 된 것은 q → s 로 대신)

MAIN_COLS = ["rid", "job_type", "crane", "block", "yard_bay", "r_release", "q_request", "a_arrival", "a_known",
             "s_start", "rh_cnt", "rh_chain_len", "rh_chain_match", "c_complete", "crane_end", "valid", "exclude_reason"]
RH_COLS = ["rid", "job_type", "crane", "block", "from_bay", "to_bay", "start", "end", "parent_rid", "chain_pos",
           "parent_chain_match"]
MAIN_T = ["r_release", "q_request", "a_arrival", "a_known", "s_start", "c_complete", "crane_end"]


def ts(col: pd.Series) -> pd.Series:
    """'2026-07-01 08:00:00' → 초 (realdata.py 와 같이 시간대 없이 그대로)."""
    d = pd.to_datetime(col, format="%Y-%m-%d %H:%M:%S", errors="coerce")
    return (d.astype("int64") // 10**9).where(d.notna()).astype("float64")


def tstr(t: float, fmt: str = "%Y-%m-%d %H:%M") -> str:
    return time.strftime(fmt, time.gmtime(t))


def boolcol(col: pd.Series) -> pd.Series:
    return col.astype(str).str.lower().isin(["true", "1", "1.0"])


# ----------------------------------------------------------------------------------------------- load
def load(a):
    os.makedirs(CACHE, exist_ok=True)
    t = time.time()
    nbay, parts = {}, []
    for f in ("job_records_agv.csv.gz", "job_records_truck.csv.gz"):
        for ch in pd.read_csv(os.path.join(REC, f), usecols=MAIN_COLS, chunksize=300_000,
                              dtype={"block": str, "yard_bay": str, "rh_chain_match": str, "valid": str,
                                     "exclude_reason": str, "job_type": str}):
            ch["yard_bay"] = pd.to_numeric(ch.yard_bay, errors="coerce")
            for k, v in ch.groupby("block").yard_bay.max().items():          # 블록 bay 수 = 24개월 최대
                if pd.notna(v):
                    nbay[k] = max(nbay.get(k, 0), int(v))
            ch = ch[(ch.s_start >= LOAD_FROM) & (ch.s_start < LOAD_TO)]
            parts.append(ch)
    m = pd.concat(parts, ignore_index=True)
    for c in MAIN_T:
        m[c] = ts(m[c])
    m["valid"] = boolcol(m.valid)
    m["rh_chain_match"] = boolcol(m.rh_chain_match)
    assert m.rid.is_unique, "본 작업 rid 가 유일하지 않음"
    m.to_pickle(os.path.join(CACHE, "main.pkl"))
    parts = []
    for ch in pd.read_csv(os.path.join(REC, "rehandle_records.csv.gz"), usecols=RH_COLS, chunksize=400_000,
                          dtype={"block": str, "job_type": str, "parent_chain_match": str}):
        ch = ch[(ch.start >= LOAD_FROM) & (ch.start < LOAD_TO)]
        parts.append(ch)
    r = pd.concat(parts, ignore_index=True)
    for c in ("start", "end"):
        r[c] = ts(r[c])
    for c in ("from_bay", "to_bay"):
        r[c] = pd.to_numeric(r[c], errors="coerce")
    r["parent_chain_match"] = boolcol(r.parent_chain_match)
    r.to_pickle(os.path.join(CACHE, "rh.pkl"))
    nbay = {k: v for k, v in nbay.items() if str(k).startswith("A") and v >= 30}
    with open(os.path.join(CACHE, "nbay.json"), "w") as f:
        json.dump(nbay, f, indent=1)
    print(f"load: 본 작업 {len(m):,} · 리핸들 {len(r):,} · 블록 {len(nbay)} ({time.time() - t:.0f}s)")


def load_btb(a):
    """BTB (블록 간 이적) MO · MI 를 원자료 WAS_ARMG_CAPA 에서 읽는다 (작업 레코드에는 없음)."""
    os.makedirs(CACHE, exist_ok=True)
    t = time.time()
    cols = ["JOB_TYPE", "MACH_NO", "WRK_START_DT", "COMP_DT", "FM_BLK", "FM_BAY", "TO_BLK", "TO_BAY"]
    try:
        import pyarrow.dataset as ds
        tab = ds.dataset(ARMG, format="parquet").to_table(columns=cols, filter=ds.field("JOB_TYPE").isin(["MO", "MI"]))
        df = tab.to_pandas()
    except ImportError:                                    # pyarrow 가 없으면 작업 레코드 때 쓴 리더 (numpy + zstd)
        sys.path.insert(0, os.path.join(REC, "scripts"))
        import pq
        df = pq.read_f(ARMG, cols, "JOB_TYPE", lambda s: s.isin(["MO", "MI"]))
    df = pd.DataFrame({
        "job_type": df.JOB_TYPE.astype(str), "crane": pd.to_numeric(df.MACH_NO, errors="coerce"),
        "start": ts(df.WRK_START_DT.astype(str).str[:19]), "end": ts(df.COMP_DT.astype(str).str[:19]),
        "from_blk": df.FM_BLK.astype(str), "from_bay": pd.to_numeric(df.FM_BAY, errors="coerce"),
        "to_blk": df.TO_BLK.astype(str), "to_bay": pd.to_numeric(df.TO_BAY, errors="coerce")})
    lo, hi = pd.Timestamp(LOAD_FROM).value // 10**9, pd.Timestamp(LOAD_TO).value // 10**9
    df = df[(df.start >= lo) & (df.start < hi) & df.crane.notna()]
    df["block"] = np.where(df.job_type == "MO", df.from_blk, df.to_blk)      # 이 이동을 한 야드 블록
    df.to_pickle(os.path.join(CACHE, "btb.pkl"))
    print(f"load_btb: MO · MI {len(df):,} ({time.time() - t:.0f}s)")


def cached():
    m = pd.read_pickle(os.path.join(CACHE, "main.pkl"))
    r = pd.read_pickle(os.path.join(CACHE, "rh.pkl"))
    with open(os.path.join(CACHE, "nbay.json")) as f:
        nbay = json.load(f)
    return m, r, nbay


def side_of(job_type: pd.Series, crane: pd.Series) -> pd.Series:
    """크레인 쪽: 홀수호기 SC · 짝수호기 LC."""
    return np.where(crane % 2 == 1, "SC", "LC")


# ----------------------------------------------------------------------------------------------- windows
def windows(a):
    m, r, nbay = cached()
    m = m[m.block.isin(nbay.keys())].copy()
    r = r[r.block.isin(nbay.keys())].copy()
    m["side"] = side_of(m.job_type, m.crane)
    m["want"] = np.where(m.job_type.isin(["DS", "LD"]), "SC", "LC")
    m["hour"] = (m.s_start // H).astype("int64")
    # 시간 칸별 집계 (블록 · 시각)
    ok = m.side == m.want
    for t in ("DS", "LD", "GI", "GO"):
        m["n_" + t.lower()] = ((m.job_type == t) & ok).astype(int)
    m["ld_rh"] = m.rh_cnt.fillna(0).where((m.job_type == "LD") & ok, 0)
    m["go_rh"] = m.rh_cnt.fillna(0).where((m.job_type == "GO") & ok, 0)
    m["invalid"] = (~m.valid).astype(int)
    m["mismatch"] = (~ok).astype(int)
    m["service"] = (m.c_complete - m.q_request).where(m.valid, 0).fillna(0)
    agg = m.groupby(["block", "hour"])[["n_ds", "n_ld", "n_gi", "n_go", "ld_rh", "go_rh", "invalid", "mismatch",
                                        "service"]].sum()
    # 크레인 가동: 본 작업(s → 크레인 종료) + AH · RH(start → end) 을 시간 칸에 나눠 더함
    mv = pd.concat([
        pd.DataFrame({"block": m.block, "side": m.side, "s": m.s_start, "e": m.crane_end.fillna(m.s_start)}),
        pd.DataFrame({"block": r.block, "side": side_of(r.job_type, r.crane), "s": r.start, "e": r.end.fillna(r.start)}),
    ], ignore_index=True)
    mv = mv[mv.e >= mv.s]
    busy = []
    h0 = (mv.s // H).astype("int64")
    for k in range(4):
        hb = h0 + k
        ov = np.minimum(mv.e, (hb + 1) * H) - np.maximum(mv.s, hb * H)
        ok = ov > 0
        busy.append(pd.DataFrame({"block": mv.block[ok], "side": mv.side[ok], "hour": hb[ok], "sec": ov[ok]}))
    busy = pd.concat(busy).groupby(["block", "hour", "side"]).sec.sum().unstack("side").fillna(0)
    busy.columns = ["busy_" + c.lower() for c in busy.columns]
    agg = agg.join(busy, how="outer").fillna(0)
    rows = []
    for blk, d in agg.groupby(level=0):
        d = d.droplevel(0)
        full = np.arange(d.index.min(), d.index.max() + 1)
        d = d.reindex(full, fill_value=0)
        r3 = d.rolling(3).sum().shift(-2)            # [h, h+3)
        r5 = d.rolling(5).sum().shift(-3)            # [h-1, h+4)
        w = pd.DataFrame({
            "block": blk, "t0": full * H,
            **{c: r3[c] for c in ("n_ds", "n_ld", "n_gi", "n_go", "ld_rh", "go_rh", "service")},
            "sc_busy": r3.busy_sc / (3 * H), "lc_busy": r3.busy_lc / (3 * H),
            "main5": r5[["n_ds", "n_ld", "n_gi", "n_go"]].sum(axis=1), "invalid5": r5.invalid, "mismatch5": r5.mismatch,
        }).dropna()
        rows.append(w)
    w = pd.concat(rows, ignore_index=True)
    w["main"] = w[["n_ds", "n_ld", "n_gi", "n_go"]].sum(axis=1)
    w["n_sc"] = w.n_ds + w.n_ld
    w["n_lc"] = w.n_gi + w.n_go
    w["start"] = [tstr(t) for t in w.t0]
    w["day"] = w.start.str[:10]
    w["month"] = w.start.str[:7]
    w["period"] = ""
    for p, (f, t) in PERIODS.items():
        # 5시간 범위 [t0-1h, t0+4h) 가 기간 안
        lo = pd.Timestamp(f).value // 10**9 + H
        hi = pd.Timestamp(t).value // 10**9 - 4 * H
        w.loc[(w.t0 >= lo) & (w.t0 <= hi), "period"] = p
    w = w[w.period != ""]
    w.to_csv(os.path.join(WORK, "windows.csv"), index=False, encoding="utf-8-sig")
    print(f"windows: {len(w):,}개 (바쁜 달 {int((w.period == 'busy').sum()):,} · 한가한 달 {int((w.period == 'quiet').sum()):,})")


# ----------------------------------------------------------------------------------------------- select
def select(a):
    w = pd.read_csv(os.path.join(WORK, "windows.csv"))
    base = ((w.main >= 1) & (w.main <= MAX_MAIN_3H) & (w.mismatch5 <= 1)
            & (w.invalid5 <= MAX_INVALID_SHARE * w.main5.clip(lower=1)) & (w.n_sc >= 3)
            & (w.sc_busy <= 1.05) & (w.lc_busy <= 1.05))       # 가동률 > 1 = 기록 겹침(끝 시각 이상) → 뺌
    w = w[base].copy()
    rng = random.Random(SEED)
    crit = {
        "L1": lambda d: d[(d.n_ld >= 9) & (d.ld_rh >= 6) & (d.sc_busy >= 0.8) & (d.lc_busy <= 0.5)]
        .assign(score=lambda x: x.ld_rh * (x.sc_busy - x.lc_busy)).sort_values("score", ascending=False),
        "L2": lambda d: d[(d.n_ld >= 9) & (d.ld_rh >= 12)].sort_values(["ld_rh", "t0"], ascending=[False, True]),
        "L3": lambda d: d[(d.sc_busy >= 0.85) & (d.lc_busy >= 0.85) & (d.n_ld >= 9) & d.ld_rh.between(3, 8)],
        "L4": lambda d: d[d.sc_busy.between(0.3, 0.65) & d.lc_busy.between(0.3, 0.7) & (d.n_ld >= 6) & d.ld_rh.between(1, 4)],
        "R": lambda d: d[(d.n_ld >= 3) & (d.main >= 15)],
        "Q": lambda d: d[(d.n_ld >= 9) & (d.main >= 15)],
    }
    picked = []
    day_all = Counter()

    def clash(r):
        for p in picked:
            if p["block"] == r.block and abs(p["t0"] - r.t0) < 5 * H:          # 같은 블록 5시간 범위 겹침
                return True
        return day_all[r.day] >= 3

    for code, name, period, n in GROUPS:
        d = crit[code](w[w.period == period])
        if code in ("L3", "L4", "R", "Q"):
            d = d.sample(frac=1, random_state=rng.randrange(10**6))
        months = sorted(d.month.unique())
        quota = {mo: n // len(months) + (i < n % len(months)) for i, mo in enumerate(months)} if code in ("R", "Q") else None
        blk, day, got = Counter(), Counter(), []
        for r in d.itertuples():
            if len(got) >= n:
                break
            if blk[r.block] >= 2 or day[r.day] >= 1 or clash(r):
                continue
            if quota is not None and sum(1 for x in got if x["month"] == r.month) >= quota[r.month]:
                continue
            row = {**r._asdict(), "group": code, "group_name": name}
            row.pop("Index", None)
            got.append(row)
            picked.append(row)
            blk[r.block] += 1
            day[r.day] += 1
            day_all[r.day] += 1
        got.sort(key=lambda x: x["t0"])
        for k, x in enumerate(got, 1):
            x["wid"] = f"{code}_{k:02d}"
        print(f"  {code} {name}: 후보 {len(d):,} → {len(got)}")
    s = pd.DataFrame(picked)
    s.to_csv(os.path.join(WORK, "selected.csv"), index=False, encoding="utf-8-sig")
    print(f"select: {len(s)}개 → {os.path.join(WORK, 'selected.csv')}")


# ----------------------------------------------------------------------------------------------- build
def build_one(sel, L, m_blk, r_blk, n_bay, btb_blk=None):
    """선택 구간 하나 → 길이 L 시간 인스턴스. btb_blk 를 주면 크레인을 쓸 수 없는 시간(BK)을 넣은 판 (exp2026u)."""
    with_bk = btb_blk is not None
    bk_n = [0]
    consumed = set()                                       # 모형의 리핸들로 쓴 AH (BK 에서 뺌)
    bk_meta = {}
    T0 = float(sel["t0"])
    t0 = T0 if L == 3 else T0 - H
    t1 = t0 + L * H
    p = dict(REAL_PARAMS, safety_margin=DEFAULT_SAFETY_MARGIN)
    report = Counter()
    seqs, timing, actual, init, ready, cranes = {"SC": [], "LC": []}, {}, [], {}, {}, {}
    window_rids = set()
    for side, types in (("SC", ("DS", "LD")), ("LC", ("GI", "GO"))):
        odd = 1 if side == "SC" else 0
        mine = m_blk[(m_blk.crane % 2 == odd)]
        jobs = mine[mine.job_type.isin(types) & (mine.s_start >= t0) & (mine.s_start < t1)].sort_values(["s_start", "rid"])
        report[f"mismatch_{side}"] += int(((mine.s_start >= t0) & (mine.s_start < t1) & ~mine.job_type.isin(types)).sum())
        cr = sorted(set(int(c) for c in jobs.crane))
        cranes[side] = cr[0] if len(cr) == 1 else cr
        cnt = Counter()
        items = []                                         # (실제 시작, 순번, Job) — 본 작업과 BK 를 시작 시각 순으로
        for j in jobs.itertuples():
            typ = j.job_type
            bay = int(j.yard_bay) if pd.notna(j.yard_bay) else -1
            if not (1 <= bay <= n_bay):
                report["skipped_bay"] += 1
                continue
            rc, rh_d = 0, None
            if typ in ("LD", "GO"):
                rc = int(j.rh_cnt) if pd.notna(j.rh_cnt) else 0
                if rc:
                    report[("ld_rh" if typ == "LD" else "go_rh")] += rc
                    # 내려놓는 bay: 바로 앞 연속 AH 사슬. 개수가 맞으면 그대로, 사슬이 더 길면 본 작업에 가까운 rc 개,
                    # 더 짧으면 모자란 위쪽은 제자리 (사슬에 없는 것은 다른 크레인이 했거나 기록이 끊긴 것)
                    ch = r_blk[(r_blk.parent_rid == j.rid) & (r_blk.job_type == "AH")].sort_values("chain_pos")
                    if len(ch):
                        to = [int(x) if pd.notna(x) and 1 <= x <= n_bay else bay for x in ch.to_bay]
                        d = to[-rc:] if len(to) >= rc else [bay] * (rc - len(to)) + to
                        rh_d = None if all(v == bay for v in d) else d
                        report["rh_restored" if len(ch) == rc else "rh_partial"] += 1
                        consumed.update(int(x) for x in (ch.rid.iloc[-rc:] if len(ch) >= rc else ch.rid))
                    else:
                        report["rh_inplace"] += 1
            # 준비 시각: AGV 실제 도착 · 트럭 요청 (없으면 요청 → 시작으로 대신)
            if typ in ("DS", "LD") and pd.notna(j.a_arrival):
                a_raw, src = j.a_arrival, "a"
            elif pd.notna(j.q_request):
                a_raw, src = j.q_request, "q"
            else:
                a_raw, src = j.s_start, "s"
            if typ in ("DS", "LD") and src != "a":
                report["agv_a_fallback"] += 1
            if src == "s":
                report["ready_from_start"] += 1
            if not j.valid:
                report["not_valid"] += 1
            a_m = max(0.0, a_raw - t0)
            if a_raw < t0:
                report["waiting_before"] += 1
            cnt[typ] += 1
            jid = f"{typ}_{cnt[typ]}"
            items.append((float(j.s_start), len(items), Job(jid, typ, bay, r_c=rc, rh_d=rh_d, a=round(a_m, 1))))
            window_rids.add(int(j.rid))
            rel = lambda v: None if pd.isna(v) else round(float(v) - t0, 1)
            timing[jid] = {"q": rel(j.q_request), "a": rel(a_raw), "r": rel(j.r_release), "a_known": rel(j.a_known),
                           "s": rel(j.s_start), "c": rel(j.c_complete), "valid": bool(j.valid), "a_from": src}
            out = j.c_complete if pd.notna(j.c_complete) else (
                j.crane_end if typ in ("LD", "GO") else j.s_start + REAL_PARAMS["pick"])
            if pd.notna(out):
                actual.append({"type": typ, "crane": side, "end": float(out) - t0, "wait": float(out) - t0 - a_m,
                               "service": (float(out) - float(j.q_request)) if pd.notna(j.q_request) else None})
        crn = set(int(c) for c in jobs.crane) or set(int(c) for c in mine.crane.unique()[:1])
        if with_bk:
            # 크레인을 쓸 수 없는 시간 BK: 이 크레인이 구간 안에서 한 모형 밖 이동 (실제 시각 · 처리시간 그대로)
            def add_bk(start, end, o, d, src):
                if not (0 <= o <= n_bay + 1 and 0 <= d <= n_bay + 1):
                    report["bk_skipped_bay"] += 1
                    return
                bk_n[0] += 1
                jid = f"BK_{bk_n[0]}"
                dur = float(min(1800.0, max(5.0, (end - start) if pd.notna(end) else 180.0)))
                items.append((float(start), len(items), Job(jid, "BK", int(o), to=int(d), p=round(dur, 1),
                                                            a=round(float(start) - t0, 1))))
                bk_meta[jid] = src
                report[f"bk_{src}_{side}"] += 1
                report[f"bk_time_{side}"] += dur
            win_r = r_blk[r_blk.crane.isin(crn) & (r_blk.start >= t0) & (r_blk.start < t1)]
            for x in win_r.itertuples():
                if int(x.rid) in consumed:
                    continue
                o = int(x.from_bay) if pd.notna(x.from_bay) else -1
                d = int(x.to_bay) if pd.notna(x.to_bay) and 1 <= x.to_bay <= n_bay else o
                add_bk(x.start, x.end, o, d, str(x.job_type))
            win_b = btb_blk[btb_blk.crane.isin(crn) & (btb_blk.start >= t0) & (btb_blk.start < t1)]
            for x in win_b.itertuples():
                tp_mo = 0 if str(x.to_blk).endswith("W") else n_bay + 1
                tp_mi = 0 if str(x.from_blk).endswith("W") else n_bay + 1
                if x.job_type == "MO":
                    add_bk(x.start, x.end, int(x.from_bay) if pd.notna(x.from_bay) else -1, tp_mo, "MO")
                else:
                    add_bk(x.start, x.end, tp_mi, int(x.to_bay) if pd.notna(x.to_bay) else -1, "MI")
            # 반대쪽 크레인 몫의 본 작업을 이 크레인이 한 것 (드묾)
            other_side = mine[~mine.job_type.isin(types) & (mine.s_start >= t0) & (mine.s_start < t1) & mine.crane.isin(crn)]
            for x in other_side.itertuples():
                b = int(x.yard_bay) if pd.notna(x.yard_bay) else -1
                o, d = {"DS": (0, b), "LD": (b, 0), "GI": (n_bay + 1, b), "GO": (b, n_bay + 1)}[x.job_type]
                add_bk(x.s_start, x.crane_end, o, d, "main")
        items.sort(key=lambda x: (x[0], x[1]))
        seqs[side] = [it[2] for it in items]
        # 시작 위치 · 준비 시각: 구간 시작 전 마지막 이동 (12시간 안, exp2026u 는 BTB 도 포함)
        prev_m = mine[mine.crane.isin(crn) & (mine.s_start < t0) & (mine.s_start >= t0 - 12 * H)]
        prev_r = r_blk[r_blk.crane.isin(crn) & (r_blk.start < t0) & (r_blk.start >= t0 - 12 * H)]
        mv = []
        for j in prev_m.itertuples():
            dest = 0 if j.job_type == "LD" else (n_bay + 1 if j.job_type == "GO" else j.yard_bay)
            mv.append((j.s_start, dest, j.crane_end if pd.notna(j.crane_end) else j.s_start))
        for j in prev_r.itertuples():
            mv.append((j.start, j.to_bay if pd.notna(j.to_bay) and 1 <= j.to_bay <= n_bay else None,
                       j.end if pd.notna(j.end) else j.start))
        if with_bk:
            prev_b = btb_blk[btb_blk.crane.isin(crn) & (btb_blk.start < t0) & (btb_blk.start >= t0 - 12 * H)]
            for j in prev_b.itertuples():
                dest = ((0 if str(j.to_blk).endswith("W") else n_bay + 1) if j.job_type == "MO"
                        else (j.to_bay if pd.notna(j.to_bay) and 1 <= j.to_bay <= n_bay else None))
                mv.append((j.start, dest, j.end if pd.notna(j.end) else j.start))
        pos = 0 if side == "SC" else n_bay + 1
        rdy = 0.0
        if mv:
            mv.sort(key=lambda x: x[0])
            last = mv[-1]
            for s_, dest, _e in reversed(mv):
                if dest is not None and pd.notna(dest):
                    pos = float(dest)
                    break
            rdy = max(0.0, float(last[2]) - t0)
        init[side], ready[side] = pos, round(rdy, 1)
    # 모형 밖 크레인 이동: 구간 안 AH · RH 중 구간 본 작업의 리핸들 사슬이 아닌 것
    in_win = r_blk[(r_blk.start >= t0) & (r_blk.start < t1)]
    other = in_win[~(in_win.parent_rid.isin(window_rids) & in_win.parent_chain_match)]
    report["other_moves"] = int(len(other))
    delta = float(p["safety_margin"]) + 1
    sc_i, lc_i = init["SC"], init["LC"]
    if sc_i + delta > lc_i:
        mid = (sc_i + lc_i) / 2
        sc_i, lc_i = max(0, mid - delta / 2), min(n_bay + 1, mid + delta / 2)
        if sc_i + delta > lc_i:
            sc_i, lc_i = max(0, lc_i - delta), max(lc_i, delta)
        report["init_adjusted"] = 1

    def agg(types, key="wait"):
        v = [x[key] for x in actual if x["type"] in types and x[key] is not None]
        return round(sum(v), 1) if v else None
    MAIN = ("DS", "LD", "GI", "GO")
    wid, code = sel["wid"], sel["group"]
    start = tstr(t0)
    meta = {
        "source": "job_records", "set": "exp2026u" if with_bk else "exp2026", "wid": wid, "group": code, "group_name": f"{code} {sel['group_name']}",
        "period": sel["period"], "block": sel["block"], "cranes": cranes, "day": start[:10],
        "window": {"start": start, "minutes": L * 60.0}, "time_window": L * H, "length_h": L,
        "window_stats_3h": {k: (round(float(sel[k]), 3) if isinstance(sel[k], (float, np.floating)) else sel[k])
                            for k in ("n_ds", "n_ld", "n_gi", "n_go", "ld_rh", "go_rh", "sc_busy", "lc_busy")},
        "experiments": ["E1", "E2", "E3"] if L == 3 else ["E2"],
        "actual": {
            "makespan": round(max(x["end"] for x in actual), 1) if actual else None,
            "truck_wait_sum": agg(MAIN), "truck_wait_internal": agg(("DS", "LD")),
            "truck_wait_external": agg(("GI", "GO")), "go_wait_sum": agg(("GO",)),
            "truck_wait_by_type": {t: agg((t,)) for t in MAIN if agg((t,)) is not None},
            "service_sum": agg(MAIN, "service"), "service_internal": agg(("DS", "LD"), "service"),
            "service_external": agg(("GI", "GO"), "service"),
            "makespan_by_crane": {c: round(max(x["end"] for x in actual if x["crane"] == c), 1)
                                  for c in ("SC", "LC") if any(x["crane"] == c for x in actual)},
            "n_jobs": len(actual),
            "note": "truck_wait_* = Σ(c − a) 모형 목적과 같은 기준 (a 는 구간 시작 전이면 0). service_* = Σ(c − q) 요청 → 서비스 종료. "
                    "모형 밖 크레인 이동(other_moves)도 실제로는 크레인 시간을 썼으므로 참고용.",
        },
        "timing": timing,
        "timing_note": "구간 시작 기준 초. q 요청 · a 준비(AGV 실제 도착, 트럭 요청) · r 작업 공개 · a_known 도착 확정 · s 실제 시작 · c 실제 서비스 종료. "
                       "S1 은 AGV 를 a − 30분에, S2 는 r 에 공개하고 a_known 에 도착 확정 (docs/experiment_mip_spec.html 2.3).",
        "report": dict(report),
    }
    if with_bk:
        meta["bk"] = {"sources": bk_meta,
                      "share": {sd: round(report.get(f"bk_time_{sd}", 0.0) / (L * H), 3) for sd in ("SC", "LC")},
                      "note": "BK = 크레인을 쓸 수 없는 시간. 출처 AH · RH (본 작업에 안 붙은 리핸들 · 사전 작업 · 정리), "
                              "MO · MI (BTB 블록 간 이적), main (반대쪽 크레인 몫 본 작업). 실제 시작 이후 · 실제 처리시간 · 정해진 순서의 실제 자리."}
    n_main = sum(1 for s_ in seqs.values() for j in s_ if j.type != "BK")
    n_bk = sum(1 for s_ in seqs.values() for j in s_ if j.type == "BK")
    name = f"[실험 {code}{' · BK' if with_bk else ''}] {wid} {sel['block']} {start} +{L}h"
    note = (f"실험 세트 exp2026 · {meta['group_name']} · {'바쁜 달' if sel['period'] == 'busy' else '한가한 달'}. "
            f"{sel['block']} SC {cranes['SC']} / LC {cranes['LC']}, {start} 부터 {L}시간. 본 작업 {n_main}개, "
            f"적하 리핸들 {report['ld_rh']} · 반출 리핸들 {report['go_rh']}개, 목적 bay 복원 {report['rh_restored']}건. "
            f"작업 레코드(analysis/job_records)에서 만듦: AGV 준비 = 실제 도착, 트럭 = 요청. 안전 여유 {p['safety_margin']} 는 가정값."
            + (f" 크레인을 쓸 수 없는 시간 BK {n_bk}개 (SC {meta['bk']['share']['SC']:.0%} · LC {meta['bk']['share']['LC']:.0%} 시간)." if with_bk else ""))
    inst = Instance(id=f"exp2026{'u' if with_bk else ''}_{wid}_{L}h", name=name,
                    block=Block(n_bay=n_bay, sc_init=sc_i, lc_init=lc_i, sc_ready=ready["SC"], lc_ready=ready["LC"]),
                    params=Params(**{k: v for k, v in p.items() if k in Params.__dataclass_fields__}),
                    seq_sc=seqs["SC"], seq_lc=seqs["LC"], created_at=time.time(), note=note, meta=meta)
    return inst


def build(a, with_bk=False):
    from app.instance_sets import SETS, stats
    from app.schema import validate
    m, r, nbay = cached()
    btb = pd.read_pickle(os.path.join(CACHE, "btb.pkl")) if with_bk else None
    s = pd.read_csv(os.path.join(WORK, "selected.csv"))
    order = [g for g, *_ in GROUPS]
    summ = []
    tag = "exp2026u" if with_bk else "exp2026"
    for L in (3, 5):
        name = f"{tag}_{L}h"
        folder = os.path.join(OUT, name)
        os.makedirs(folder, exist_ok=True)
        for f in os.listdir(folder):
            if f.endswith(".json"):
                os.remove(os.path.join(folder, f))
        rows = []
        for sel in s.to_dict("records"):
            blk = sel["block"]
            inst = build_one(sel, L, m[m.block == blk], r[r.block == blk], int(nbay[blk]),
                             btb[btb.block == blk] if with_bk else None)
            err = validate(inst)["errors"]
            if err:
                print(f"  [!] {inst.id}: {err[:3]}")
            with open(os.path.join(folder, inst.id + ".json"), "w", encoding="utf-8") as f:
                json.dump(inst.to_dict(), f, ensure_ascii=False)
            st = stats(inst)
            mt, act = inst.meta, inst.meta["actual"]
            row = {"id": inst.id, "key": sel["wid"], "name": inst.name, "group": sel["group"],
                   "label": sel["group_name"], "desc": f"{blk} {mt['window']['start']}",
                   "date": mt["window"]["start"][:10], "time": mt["window"]["start"][11:], "block": blk,
                   "period": sel["period"], "seed": None, "rho_target": [sel["sc_busy"], sel["lc_busy"]],
                   "jobs": inst.num_jobs(), **st,
                   "actual_wait": act["truck_wait_sum"], "actual_service": act["service_sum"],
                   "actual_makespan": act["makespan"], "other_moves": mt["report"].get("other_moves", 0),
                   "not_valid": mt["report"].get("not_valid", 0), "experiments": mt["experiments"],
                   **({"bk_share_sc": mt["bk"]["share"]["SC"], "bk_share_lc": mt["bk"]["share"]["LC"]} if with_bk else {})}
            rows.append(row)
            summ.append({"set": name, **{k: v for k, v in row.items() if not isinstance(v, list)}, **mt["report"]})
        rows.sort(key=lambda x: (order.index(x["group"]) if x["group"] in order else 9, x["key"]))
        with open(os.path.join(folder, "index.json"), "w", encoding="utf-8") as f:
            json.dump({"set": name, "title": SETS[name]["title"], "note": SETS[name]["note"], "rows": rows},
                      f, ensure_ascii=False, indent=1)
        print(f"build: {name} {len(rows)}개 → {folder}")
    pd.DataFrame(summ).to_csv(os.path.join(WORK, f"summary{'_u' if with_bk else ''}.csv"), index=False, encoding="utf-8-sig")


def build_u(a):
    build(a, with_bk=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["load", "load_btb", "windows", "select", "build", "build_u", "all"])
    a = ap.parse_args()
    os.makedirs(WORK, exist_ok=True)
    steps = ["load", "load_btb", "windows", "select", "build", "build_u"] if a.step == "all" else [a.step]
    for st in steps:
        globals()[st](a)


if __name__ == "__main__":
    main()
