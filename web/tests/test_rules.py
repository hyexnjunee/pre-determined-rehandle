"""Constraint/property tests; --mip also pins heuristic schedules in original MIPs."""
import argparse
import contextlib
import io
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.schema import small_instance, default_instance, Instance, Job, Params, validate
from app.generator import generate
from app.methods.rules import LonRemRule, RemReqRule, AssistRule, tasks_of, decode, verify, initial_schedule
from app.methods.rule_ls import RuleLocalSearch
from app.methods.rolling import NOHELP_FIXED
from app.methods.decoder import decode as fixed_decode
from app.methods.baseline import BaselineRehandle
from app.methods.coop import CoopRehandle
from app.comparison import comparison_metrics
from app import nbrunner

MIP = "--mip" in sys.argv
if MIP: sys.argv.remove("--mip")

class RulesTests(unittest.TestCase):
    def solve(self,m,inst,**opts):
        with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            return m.solve(inst,opts)

    def test_rh_handle(self):
        """rehandle 의 집기 + 놓기를 본 작업과 따로: 비우면 예전과 같고, 주면 다른 bay 로 옮기는 rehandle 만 달라진다."""
        inst=default_instance(); p=inst.params
        base,_,_=tasks_of(inst,True)
        inst.params.rh_handle=p.pick+p.drop
        same,_,_=tasks_of(inst,True)
        self.assertEqual({k:v.duration for k,v in base.items()},{k:v.duration for k,v in same.items()})
        inst.params.rh_handle=0.5
        t,_,_=tasks_of(inst,True)
        moved=[k for k,v in t.items() if v.type=="RH" and v.o!=v.d]; self.assertTrue(moved)
        for k,v in t.items():
            if k in moved: self.assertAlmostEqual(v.duration,abs(v.o-v.d)*p.t_hat+0.5)
            else: self.assertEqual(v.duration,base[k].duration)
        self.assertEqual(Instance.from_dict(inst.to_dict()).params.rh_handle,0.5)

    def test_pick_by_crane(self):
        """크레인별 본 작업 집기 · 놓기 (2026-12-01): 비우면 예전과 같고, 주면 그 크레인의 본 작업만 달라진다 (rehandle · BK 는 그대로).
        양하 · 반입 트럭 출발 = 시작 + 그 크레인의 집기. --mip 이면 노트북 세 개가 같은 값을 받아들이는지도 본다."""
        from app.methods.rules import objective
        inst=generate(seed=4,n_ds=2,n_ld=2,n_gi=2,n_go=2,rh_prob=1,rh_max=2,rh_move_prob=.7); p=inst.params
        base,_,_=tasks_of(inst,True)
        self.assertFalse(p.by_crane())
        p.pick_sc,p.drop_sc,p.pick_lc,p.drop_lc=p.pick,p.drop,p.pick,p.drop
        same,_,_=tasks_of(inst,True)
        self.assertEqual({k:v.duration for k,v in base.items()},{k:v.duration for k,v in same.items()})
        p.pick_sc,p.drop_sc,p.pick_lc,p.drop_lc=None,None,p.pick*3,p.drop*2.5
        self.assertTrue(p.by_crane())
        t,_,_=tasks_of(inst,True)
        for k,v in t.items():
            if v.type in ("GI","GO"): self.assertAlmostEqual(v.duration,abs(v.o-v.d)*p.t_hat+p.pick*3+p.drop*2.5)
            else: self.assertEqual(v.duration,base[k].duration,k)
        back=Instance.from_dict(inst.to_dict()).params
        self.assertEqual((back.pick_sc,back.pick_lc,back.drop_lc),(None,p.pick*3,p.drop*2.5))
        self.assertFalse(validate(inst)["errors"])
        for m in (RuleLocalSearch(),AssistRule(),LonRemRule()):
            r=self.solve(m,inst,objective="truck_wait",draw_notebook_figure=False)
            self.assertTrue(r.feasible,r.error)
            for e in r.schedule:
                if e.kind=="main" and e.job_type=="GI": self.assertAlmostEqual(e.truck_out,e.start+p.pick*3)
                if e.kind=="main" and e.job_type=="DS": self.assertAlmostEqual(e.truck_out,e.start+p.pick)
        from app.registry import build_registry
        reg=build_registry(str(Path(__file__).resolve().parents[2]/"model"))
        ro=self.solve(reg["rolling_rule_ls"],inst,objective="truck_wait",time_limit=1,draw_notebook_figure=False)
        self.assertTrue(ro.feasible,ro.error)
        if not MIP: return
        nbdir=str(Path(__file__).resolve().parents[2]/"model")
        from app.methods.coop_swap import CoopSwap
        opts=dict(objective="truck_wait",draw_notebook_figure=False,time_limit=20,threads=2)
        fx=self.solve(RuleLocalSearch(),inst,objective="truck_wait",draw_notebook_figure=False,**NOHELP_FIXED)
        ls=self.solve(RuleLocalSearch(),inst,objective="truck_wait",draw_notebook_figure=False)
        co=self.solve(CoopRehandle(nbdir),inst,ld_lookahead_min=ls.metrics["ld_lookahead"]/60,**opts)
        self.assertEqual(co.status,"OPTIMAL",co.error)
        self.assertLessEqual(co.objective,ls.objective+1e-5)
        for e in co.schedule:
            if e.kind=="main" and e.job_type in ("GI","GO"): self.assertAlmostEqual(e.end-e.start,abs(e.o-e.d)*p.t_hat+p.pick*3+p.drop*2.5,places=4)
            if e.kind=="main" and e.job_type=="GI": self.assertAlmostEqual(e.truck_out,e.start+p.pick*3,places=4)
        ba=self.solve(BaselineRehandle(nbdir),inst,**opts)
        self.assertEqual(ba.status,"OPTIMAL",ba.error)
        base_ls=self.solve(LonRemRule(),inst,objective="truck_wait")
        self.assertLessEqual(ba.objective,base_ls.objective+1e-5)
        sw=self.solve(CoopSwap(nbdir),inst,ld_lookahead_min=ls.metrics["ld_lookahead"]/60,swap_window=0,**opts)
        self.assertEqual(sw.status,"OPTIMAL",sw.error)
        self.assertAlmostEqual(sw.objective,co.objective,places=4)
        # 규칙 LS 스케줄을 협업 노트북에 고정해 넣으면 같은 목적값
        import tempfile
        from app import nbrunner as nb
        adapter=CoopRehandle(nbdir)
        with tempfile.NamedTemporaryFile(suffix=".log") as f,contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            outcome=nb.execute_cells(adapter.build_cells(inst,dict(opts,ld_lookahead_min=ls.metrics["ld_lookahead"]/60),f.name)[:-1])
            self.assertTrue(outcome.ok,outcome.error)
            ns=outcome.namespace; model=ns["model"]
            for e in ls.schedule:
                ns["s"][e.task].LB=ns["s"][e.task].UB=e.start
                if e.kind=="RH":
                    for c in ns["cand"][e.task]: ns["x"][e.task,c].LB=ns["x"][e.task,c].UB=int(c==e.crane)
            ns["makespan"].LB=ns["makespan"].UB=ls.makespan
            model.Params.OutputFlag=0; model.Params.TimeLimit=10; model.optimize()
            self.assertGreater(model.SolCount,0,model.Status)
            self.assertAlmostEqual(model.ObjVal,ls.objective,places=5)
            model.dispose()

    def test_random_feasibility(self):
        for seed in range(30):
            inst=generate(seed=seed,n_ds=2,n_ld=2,n_gi=2,n_go=3,rh_prob=.8,rh_move_prob=.7)
            for method in (LonRemRule(),RemReqRule(),AssistRule()):
                res=self.solve(method,inst,objective="truck_wait",passes=2)
                self.assertTrue(res.feasible,(seed,method.key,res.error))
                self.assertTrue(res.metrics["constraint_verified"])
                self.assertIsNone(res.mip_gap)
                self.assertIsNone(res.best_bound)
                if not method.split:
                    self.assertEqual(res.metrics["n_assisted"],0)

    def test_single_crane_fractional_empty_go(self):
        inst=Instance(seq_sc=[Job("DS_1","DS",8,a=70),Job("LD_1","LD",6,r_c=1,rh_d=[5])],
                      params=Params(t_hat=.4,pick=.7,drop=.3,rh_inplace=2.1))
        for name in ("makespan","truck_wait","go_wait"):
            for m in (LonRemRule(),RemReqRule(),AssistRule()):
                res=self.solve(m,inst,objective=name)
                self.assertTrue(res.feasible,res.error)
                self.assertGreaterEqual(res.objective,0)

    def test_insertion_does_not_worsen_and_no_delay(self):
        for seed in range(10):
            inst=generate(seed=seed,n_ds=2,n_ld=1,n_gi=1,n_go=3,rh_prob=1,sc_gap=60)
            tasks,seq,prec=tasks_of(inst,True,3600.0)
            from app.methods.rules import objective
            for name in ("makespan","truck_wait","go_wait"):
                st=initial_schedule(inst,tasks,seq,prec,name,"lonrem")
                res=self.solve(AssistRule(),inst,objective=name,no_delay=True)
                self.assertTrue(res.feasible,res.error)
                self.assertLessEqual(res.objective,objective(inst,tasks,st,name)+1e-7)
                for entry in res.schedule:
                    if entry.kind=="main" and entry.crane=="SC":
                        self.assertLessEqual(entry.start,st[entry.task]+1e-7)

    def test_fixed_order_nohelp(self):
        """고정 순서 · 협업 없음 (= 규칙 LS 초기해): 지원 · 교환 0, 정해진 순서 그대로 디코더 시각과 같음, 제약 통과.
        규칙 LS 는 초기해보다 나빠지지 않고, 지원 rehandle 은 반출이면 트럭 도착 뒤."""
        from app.methods.rules import objective
        for seed in range(25):
            inst=generate(seed=seed,n_ds=2,n_ld=2,n_gi=2,n_go=3,rh_prob=.8,rh_move_prob=.7,sc_gap=40,lc_gap=15)
            for H in (0,60):
                fx=self.solve(RuleLocalSearch(),inst,objective="truck_wait",ld_lookahead_min=H,draw_notebook_figure=False,**NOHELP_FIXED)
                self.assertTrue(fx.feasible,(seed,fx.error))
                self.assertEqual(fx.metrics["n_assisted"],0)
                self.assertEqual(fx.metrics["ls_iterations"],0)
                self.assertAlmostEqual(fx.objective,fx.metrics["no_help_objective"],places=6)
                tasks,seqs,prec=tasks_of(inst,True,H*60.0)
                st=fixed_decode(inst,tasks,seqs,prec,"truck_wait",True,None)
                self.assertAlmostEqual(fx.objective,objective(inst,tasks,st,"truck_wait"),places=6)
                for c,seq in seqs.items():
                    got=[e.task for e in sorted((e for e in fx.schedule if e.crane==c),key=lambda e:(e.start,e.end))]
                    self.assertEqual(got,seq,(seed,c))
                ls=self.solve(RuleLocalSearch(),inst,objective="truck_wait",ld_lookahead_min=H,time_limit=5,draw_notebook_figure=False)
                self.assertTrue(ls.feasible,(seed,ls.error))
                self.assertEqual(ls.metrics["start_from"],"고정 순서 · 협업 없음")
                self.assertAlmostEqual(ls.metrics["no_help_objective"],fx.objective,places=6)
                self.assertLessEqual(ls.objective,fx.objective+1e-6)
                # 반출 rehandle 은 외부트럭 도착(요청) 뒤, 적하 rehandle 은 AGV 도착 H분 전부터 (고정 규칙)
                ready={e.task:e.ready for e in ls.schedule}
                typ={e.task:e.job_type for e in ls.schedule if e.kind=="main"}
                for e in ls.schedule:
                    if e.kind=="RH":
                        lo=ready[e.parent]-(H*60 if typ[e.parent]=="LD" else 0)
                        self.assertGreaterEqual(e.start+1e-7,lo,(seed,H,e.task))

    def test_ld_lookahead(self):
        """적하 rehandle 사전 정보: LD RH 시작 가능 시각 = max(0, a−H), 반출은 그대로. 지원·제약 통과."""
        from app.generator import LD_PRESET
        pre={k:v for k,v in LD_PRESET.items() if k not in ("params","note")}
        for seed in range(12):
            inst=generate(seed=seed,params=Params(**LD_PRESET["params"]),**pre)
            for m in (RuleLocalSearch(),):
                r=self.solve(m,inst,objective="truck_wait",ld_lookahead_min=30,time_limit=2,draw_notebook_figure=False)
                self.assertTrue(r.feasible,(seed,r.error))
                self.assertEqual(r.metrics["ld_lookahead"],1800)
                job={j.id:j for j in inst.seq_sc+inst.seq_lc}
                for e in r.schedule:
                    if e.kind=="RH":
                        a=inst.ready(job[e.parent])
                        want=max(0,a-1800) if job[e.parent].type=="LD" else a
                        self.assertAlmostEqual(e.ready,want,places=6)
                        self.assertGreaterEqual(e.start+1e-7,want)

    def test_crane_ready(self):
        """CRANE_READY: 크레인이 비는 시각 · 시작 위치를 주면 그 뒤에만 시작, 0 이면 예전과 같다."""
        inst=default_instance()
        base=self.solve(RuleLocalSearch(),inst,objective="truck_wait",draw_notebook_figure=False,**NOHELP_FIXED)
        inst2=Instance.from_dict(inst.to_dict()); inst2.block.sc_ready=40.0; inst2.block.lc_ready=15.0
        r=self.solve(RuleLocalSearch(),inst2,objective="truck_wait",draw_notebook_figure=False,**NOHELP_FIXED)
        self.assertTrue(r.feasible,r.error)
        for e in r.schedule:
            self.assertGreaterEqual(e.start+1e-7,{"SC":40.0,"LC":15.0}[e.crane])
        inst3=Instance.from_dict(inst.to_dict())
        self.assertAlmostEqual(self.solve(RuleLocalSearch(),inst3,objective="truck_wait",draw_notebook_figure=False,**NOHELP_FIXED).objective,base.objective)

    def test_rolling(self):
        """롤링 호라이즌: (1) 정보를 처음부터 다 알면(H·ET 매우 큼) 정적 고정 순서 · 협업 없음과 같은 스케줄,
        (2) AGV 60분 전 · ET 도착 시 공개에서도 노트북 제약 통과, 반출 RH 는 도착 뒤, 적하 RH 는 a−H 뒤."""
        from app.generator import LD_PRESET
        from app.registry import build_registry
        reg=build_registry(str(Path(__file__).resolve().parents[2]/"model"))
        pre={k:v for k,v in LD_PRESET.items() if k not in ("params","note")}
        for seed in range(6):
            inst=generate(seed=seed,params=Params(**LD_PRESET["params"]),**pre)
            ro=reg["rolling_nohelp"]
            full=self.solve(RuleLocalSearch(),inst,objective="truck_wait",
                            ld_lookahead_min=1e5,draw_notebook_figure=False,**NOHELP_FIXED)
            one=self.solve(ro,inst,objective="truck_wait",agv_info_min=1e5,et_info_min=1e5,draw_notebook_figure=False)
            self.assertEqual(one.metrics["replans"],1)
            self.assertAlmostEqual(one.objective,full.objective,places=6)
            for key in ("rolling_rule_ls","rolling_nohelp"):
                r=self.solve(reg[key],inst,objective="truck_wait",agv_info_min=60,time_limit=1,draw_notebook_figure=False)
                self.assertTrue(r.feasible,(seed,key,r.error))
                self.assertGreater(r.metrics["replans"],1)
                job={j.id:j for j in inst.seq_sc+inst.seq_lc}
                for e in r.schedule:
                    if e.kind=="RH":
                        a=inst.ready(job[e.parent])
                        want=max(0,a-3600) if job[e.parent].type=="LD" else a
                        self.assertGreaterEqual(e.start+1e-7,want)
                if key=="rolling_nohelp":
                    self.assertFalse(any(e.assisted for e in r.schedule))

    def test_instance_sets(self):
        """5시간 실험 세트: 시드 고정(두 번 만들어도 같음), 도착은 5시간 안, 부하 맞춘 것은 목표 ± 0.04, 균형 27 + 극단 16."""
        from app.instance_sets import build_set, stats, TOL, T5H
        a=build_set(); b=build_set()
        self.assertEqual([i.to_dict() for _,i in a],[i.to_dict() for _,i in b])
        self.assertEqual(sum(s["group"]=="균형" for s,_ in a),27)
        self.assertEqual(sum(s["group"]=="극단" for s,_ in a),16)
        self.assertEqual(len({i.id for _,i in a}),43)
        from app.schema import validate
        for s,i in a:
            self.assertFalse(validate(i)["errors"],i.name)
            self.assertLess(max(i.ready(j) for j in i.jobs()),T5H)
            if s["match"]:
                st=stats(i)
                self.assertLessEqual(abs(st["rho_sc"]-s["rho_sc"]),TOL+1e-9,i.name)
                self.assertLessEqual(abs(st["rho_lc"]-s["rho_lc"]),TOL+1e-9,i.name)

    def test_rolling_periodic(self):
        """일정 간격 투입: 첫 정보 시각부터 Δ분마다, 작업은 자기가 투입된 시점(정보 공개 뒤 첫 투입) 전에 시작하지 않음, 제약 통과."""
        from app.generator import LD_PRESET
        from app.registry import build_registry
        reg=build_registry(str(Path(__file__).resolve().parents[2]/"model"))
        pre={k:v for k,v in LD_PRESET.items() if k not in ("params","note")}
        for seed in range(4):
            inst=generate(seed=seed,params=Params(**LD_PRESET["params"]),**pre)
            for iv in (15,30):
                r=self.solve(reg["rolling_rule_ls"],inst,objective="truck_wait",agv_info_min=60,time_limit=1,
                             replan_mode="일정 간격",replan_interval_min=iv,draw_notebook_figure=False)
                self.assertTrue(r.feasible,(seed,iv,r.error))
                ts=r.metrics["replan_times"]
                self.assertTrue(all(abs((b-a)-iv*60)<1e-6 for a,b in zip(ts,ts[1:])))
                self.assertEqual(sum(r.metrics["replan_added"]),inst.num_jobs())
                job={j.id:j for j in inst.seq_sc+inst.seq_lc}
                for e in r.schedule:
                    jid=e.parent or e.task; j=job[jid]
                    rev=max(0,inst.ready(j)-(3600 if j.type in ("DS","LD") else 0))
                    rel=min(t for t in ts if t>=rev-1e-6)
                    self.assertGreaterEqual(e.start+1e-6,rel,(e.task,rev,rel))

    def test_rolling_freeze_and_actual(self):
        """작업 지시 동결: 끄면 동결 0, 켜면(시간 제한 없음) 동결이 생기고 제약 통과 · 실제 기록(meta.actual)이 있으면 대비 % 를 남김."""
        from app.generator import LD_PRESET
        from app.registry import build_registry
        reg=build_registry(str(Path(__file__).resolve().parents[2]/"model"))
        pre={k:v for k,v in LD_PRESET.items() if k not in ("params","note")}
        seen=0
        for seed in range(4):
            inst=generate(seed=seed,params=Params(**LD_PRESET["params"]),**pre)
            off=self.solve(reg["rolling_rule_ls"],inst,objective="truck_wait",agv_info_min=60,freeze_tasks=0,time_limit=1,draw_notebook_figure=False)
            self.assertTrue(off.feasible,off.error); self.assertEqual(off.metrics["frozen_tasks"],0)
            for w in (0,10):
                on=self.solve(reg["rolling_rule_ls"],inst,objective="truck_wait",agv_info_min=60,freeze_tasks=2,
                              freeze_window_min=w,time_limit=1,draw_notebook_figure=False)
                self.assertTrue(on.feasible,(seed,w,on.error))
                if w==0: seen+=on.metrics["frozen_tasks"]
        self.assertGreater(seen,0)
        inst.meta={"actual":{"truck_wait_sum":10000.0,"truck_wait_internal":4000.0,"truck_wait_external":6000.0,"makespan":9000.0}}
        r=self.solve(reg["rolling_nohelp"],inst,objective="truck_wait",agv_info_min=60,draw_notebook_figure=False)
        self.assertAlmostEqual(r.metrics["vs_actual_pct"],round(100*(r.metrics["truck_wait_sum"]-10000)/10000,2))

    @unittest.skipUnless(MIP,"use --mip (Gurobi) for the rolling baseline MIP")
    def test_rolling_baseline(self):
        """롤링 비교군 MIP: 정보를 처음부터 다 주면 정적 비교군과 같은 값, rehandle 은 본 작업 안(RH 막대 없음 · 지원 없음),
        AGV 60분 전 · 동결 켜도 비교군 노트북 제약 통과 (해를 비교군 노트북에 고정해 같은 목적값)."""
        from app.generator import LD_PRESET
        from app.registry import build_registry
        import tempfile
        nbdir=str(Path(__file__).resolve().parents[2]/"model")
        reg=build_registry(nbdir)
        pre={k:v for k,v in LD_PRESET.items() if k not in ("params","note")}
        for seed in range(3):
            inst=generate(seed=seed,params=Params(**LD_PRESET["params"]),**pre)
            st=self.solve(reg["baseline"],inst,objective="truck_wait",draw_notebook_figure=False,time_limit=30,threads=2)
            one=self.solve(reg["rolling_baseline"],inst,objective="truck_wait",agv_info_min=1e5,et_info_min=1e5,
                           draw_notebook_figure=False,time_limit=30,threads=2)
            self.assertEqual(one.metrics["replans"],1)
            self.assertAlmostEqual(one.objective,st.objective,places=2)
            for fr in (0,1):
                r=self.solve(reg["rolling_baseline"],inst,objective="truck_wait",agv_info_min=60,freeze_tasks=fr,
                             draw_notebook_figure=False,time_limit=10,threads=2)
                self.assertTrue(r.feasible,(seed,fr,r.error))
                self.assertFalse(any(e.kind=="RH" or e.assisted for e in r.schedule))
                adapter=BaselineRehandle(nbdir)
                opts=dict(objective="truck_wait",draw_notebook_figure=False,time_limit=10,threads=2)
                with tempfile.NamedTemporaryFile(suffix=".log") as f,contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
                    outcome=nbrunner.execute_cells(adapter.build_cells(inst,opts,f.name)[:-1])
                    self.assertTrue(outcome.ok,outcome.error)
                    ns=outcome.namespace; model=ns["model"]
                    for e in r.schedule:
                        ns["s"][e.task].LB=ns["s"][e.task].UB=e.start
                    ns["makespan"].LB=ns["makespan"].UB=r.makespan
                    model.Params.OutputFlag=0; model.Params.TimeLimit=10
                    model.optimize()
                    self.assertGreater(model.SolCount,0,(seed,fr,model.Status))
                    self.assertAlmostEqual(model.ObjVal,r.objective,places=5)
                    model.dispose()
            # 직전 계획 초기해 · 동결을 켠 롤링 협업 MIP 도 제약 통과
            r=self.solve(reg["rolling_coop"],inst,objective="truck_wait",agv_info_min=60,freeze_tasks=1,warm_start=True,
                         draw_notebook_figure=False,time_limit=10,threads=2)
            self.assertTrue(r.feasible,(seed,r.error))
            self.assertGreater(r.metrics["warm_starts"],0)

    def test_instance_sets_10h(self):
        """10시간 세트: 균형 18 · 대규모 6 · 몰림 20, 도착은 10시간 안 · 크레인 순서대로, 평균 부하 목표 ± 0.04,
        몰림은 가장 바쁜 1시간 부하가 평균보다 확실히 큼, 대규모는 작업 200개 이상."""
        from app.instance_sets import build_set, stats, TOL, T10H
        from app.schema import validate
        a=build_set("rolling10h")
        g=lambda name: [x for x in a if x[0]["group"]==name]
        self.assertEqual((len(g("균형")),len(g("대규모")),len(g("몰림"))),(18,6,20))
        self.assertEqual(len({i.id for _,i in a}),44)
        for s,i in a:
            self.assertFalse(validate(i)["errors"],i.name)
            for seq in (i.seq_sc,i.seq_lc):
                arr=[i.ready(j) for j in seq]
                self.assertEqual(arr,sorted(arr),i.name)
                self.assertLess(arr[-1],T10H)
            st=stats(i)
            self.assertLessEqual(abs(st["rho_sc"]-s["rho_sc"]),TOL+1e-9,i.name)
            self.assertLessEqual(abs(st["rho_lc"]-s["rho_lc"]),TOL+1e-9,i.name)
            if s["group"]=="몰림":
                self.assertGreater(max(st["rho_peak_sc"],st["rho_peak_lc"]),1.3,i.name)
            if s["group"]=="대규모":
                self.assertGreaterEqual(i.num_jobs(),200,i.name)

    def test_instance_sets_loading(self):
        """적하 중심 세트: 적하 비중 18 · 적하 RH 6 · 선박 패턴 12, 적하 비중 맞음, 양하 후 적하 순서, 적하 장치 위치."""
        from app.instance_sets import build_set, stats, TOL, T10H
        from app.schema import validate
        a=build_set("loading10h")
        self.assertEqual(len(a),36)
        for s,i in a:
            self.assertFalse(validate(i)["errors"],i.name)
            st=stats(i)
            if "ld_share" in s:
                self.assertAlmostEqual(st["ld_share"],s["ld_share"],delta=0.02)
            if s["match"]:
                self.assertLessEqual(abs(st["rho_sc"]-s["rho_sc"]),TOL+1e-9,i.name)
            arr=[i.ready(j) for j in i.seq_sc]
            self.assertEqual(arr,sorted(arr)); self.assertLess(arr[-1],T10H)
            if s.get("sc_order")=="ds_then_ld":
                t="".join(j.type[0] for j in i.seq_sc)
                self.assertEqual(t,"D"*t.count("D")+"L"*t.count("L"))
            if s.get("gen",{}).get("ld_bay")=="land":
                import statistics
                self.assertGreater(statistics.median(j.bay for j in i.seq_sc if j.type=="LD"),i.block.n_bay*0.6)

    def test_generator_arrival_and_go_bay(self):
        """도착 방식(일정·포아송·몰림)과 GO bay 위치 옵션: 순서대로 도착, 평균 간격 유지, bay 범위."""
        import statistics
        gaps={"poisson":[], "burst":[]}
        for seed in range(60):
            for arr in ("poisson","burst"):
                inst=generate(seed=seed,n_ds=2,n_ld=2,n_gi=3,n_go=5,lc_gap=100,sc_gap=50,arrival=arr,burst_size=3)
                a=[j.a for j in inst.seq_lc]
                self.assertEqual(a,sorted(a)); self.assertEqual(a[0],0)
                gaps[arr].append(a[-1]/(len(a)-1))
                if arr=="burst": self.assertEqual(a[:3],[0,0,0])
        self.assertAlmostEqual(statistics.mean(gaps["poisson"]),100,delta=15)
        for gb,lo,hi in (("sea",1,30),("land",31,60)):
            bays=[j.bay for s in range(80) for j in generate(seed=s,n_bay=60,n_go=5,go_bay=gb).seq_lc if j.type=="GO"]
            self.assertTrue(all(1<=b<=60 for b in bays))
            self.assertTrue(lo<=statistics.median(bays)<=hi,(gb,statistics.median(bays)))

    def test_determinism_and_limit(self):
        inst=default_instance()
        a=self.solve(AssistRule(),inst,objective="truck_wait")
        b=self.solve(AssistRule(),inst,objective="truck_wait")
        self.assertEqual(a.schedule,b.schedule)
        r=self.solve(AssistRule(),inst,time_limit=.001)
        self.assertTrue(r.feasible)
        self.assertEqual(r.status,"HEURISTIC_LIMIT")
        nbrunner.request_cancel()
        try:
            r=self.solve(AssistRule(),inst)
            self.assertTrue(r.feasible)
            self.assertEqual(r.status,"CANCELLED")
        finally:
            nbrunner.clear_cancel()

    def test_broken_schedule_detected(self):
        inst=small_instance()
        for split in (False,True):
            tasks,seq,prec=tasks_of(inst,split)
            st={t:0 for t in tasks}
            self.assertTrue(verify(inst,tasks,seq,prec,st,split))

    def test_comparison_labels(self):
        from app.methods.base import MethodResult
        ref=MethodResult(method="baseline",label="MIP",feasible=True,status="TIME_LIMIT",objective=10,
                         best_bound=8,objective_name="makespan",wall_time=2)
        r=MethodResult(method="lonrem",label="rule",objective=12,objective_name="makespan",wall_time=.1,
                       metrics={"comparison_reference":"baseline"})
        cmp=comparison_metrics(r,{"baseline":ref})
        self.assertIsNone(cmp["rpd_pct"])
        self.assertEqual(cmp["incumbent_deviation_pct"],20)
        ref.status="OPTIMAL"
        self.assertEqual(comparison_metrics(r,{"baseline":ref})["rpd_pct"],20)

    @unittest.skipUnless(MIP,"use --mip to validate in original notebooks")
    def test_original_notebook_accepts_fixed_schedules(self):
        from app import nbrunner as nb
        import tempfile
        nbdir=str(Path(__file__).resolve().parents[2]/"model")
        for inst in (small_instance(),generate(seed=4,n_ds=1,n_ld=1,n_gi=1,n_go=2,rh_prob=1,rh_max=2)):
            for name in ("makespan","truck_wait","go_wait"):
                for rule in (LonRemRule(),RemReqRule(),AssistRule(),RuleLocalSearch()):
                    r=self.solve(rule,inst,objective=name)
                    split=getattr(rule,"split",True)
                    adapter=CoopRehandle(nbdir) if split else BaselineRehandle(nbdir)
                    opts=dict(objective=name,draw_notebook_figure=False,time_limit=10,threads=2)
                    if split and r.metrics.get("ld_lookahead") is not None:
                        opts.update(ld_lookahead_min=r.metrics["ld_lookahead"]/60)
                    with tempfile.NamedTemporaryFile(suffix=".log") as f,contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
                        cells=adapter.build_cells(inst,opts,f.name)
                        # Execute all model-building cells, excluding optimize/result cell.
                        outcome=nb.execute_cells(cells[:-1])
                        self.assertTrue(outcome.ok,outcome.error)
                        ns=outcome.namespace
                        model=ns["model"]
                        for e in r.schedule:
                            ns["s"][e.task].LB=ns["s"][e.task].UB=e.start
                            if e.kind=="RH":
                                for c in ns["cand"][e.task]:
                                    ns["x"][e.task,c].LB=ns["x"][e.task,c].UB=int(c==e.crane)
                        ns["makespan"].LB=ns["makespan"].UB=r.makespan
                        model.Params.OutputFlag=0
                        model.Params.TimeLimit=10
                        model.optimize()
                        self.assertGreater(model.SolCount,0,(inst.id,name,rule.key,model.Status))
                        self.assertAlmostEqual(model.ObjVal,r.objective,places=5)
                        model.dispose()
                    opt=self.solve(adapter,inst,**opts)
                    self.assertEqual(opt.status,"OPTIMAL",opt.error)
                    self.assertLessEqual(opt.objective,r.objective+1e-5)
        # 롤링 호라이즌 최종 스케줄도 노트북 제약 통과 (AGV 30분 전 · ET 도착 시 공개)
        from app.registry import build_registry
        reg=build_registry(nbdir)
        for seed in (3,4,9):
            inst=generate(seed=seed,n_ds=2,n_ld=2,n_gi=1,n_go=2,rh_prob=1,rh_max=2,sc_gap=60,lc_gap=80)
            for key in ("rolling_rule_ls","rolling_nohelp","rolling_coop"):
                r=self.solve(reg[key],inst,objective="truck_wait",agv_info_min=0.5,time_limit=10,threads=2,draw_notebook_figure=False)
                self.assertTrue(r.feasible,(seed,key,r.error))
                opts=dict(objective="truck_wait",draw_notebook_figure=False,time_limit=10,threads=2,
                          ld_lookahead_min=0.5)
                adapter=CoopRehandle(nbdir)
                with tempfile.NamedTemporaryFile(suffix=".log") as f,contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
                    outcome=nb.execute_cells(adapter.build_cells(inst,opts,f.name)[:-1])
                    self.assertTrue(outcome.ok,outcome.error)
                    ns=outcome.namespace; model=ns["model"]
                    for e in r.schedule:
                        ns["s"][e.task].LB=ns["s"][e.task].UB=e.start
                        if e.kind=="RH":
                            for c in ns["cand"][e.task]:
                                ns["x"][e.task,c].LB=ns["x"][e.task,c].UB=int(c==e.crane)
                    ns["makespan"].LB=ns["makespan"].UB=r.makespan
                    model.Params.OutputFlag=0; model.Params.TimeLimit=10
                    model.optimize()
                    self.assertGreater(model.SolCount,0,(seed,key,model.Status))
                    self.assertAlmostEqual(model.ObjVal,r.objective,places=5)
                    model.dispose()

    def test_coop_swap(self):
        """보완 ver (본 작업 순서 교환): K=0 이면 협업 모델과 같은 값 · K=2 면 같거나 좋아짐 ·
        기본은 적하끼리도 교환 가능(고정 없음), swap_fixed_ld 를 켜면 적하 순서 유지 · 고정 없음이 같거나 좋음 ·
        독립 검사(rules.verify, swap 허용) 통과 · 해를 보완 ver 노트북에 고정해 같은 목적값 · 롤링판도 제약 통과."""
        from app.generator import LD_PRESET
        from app.registry import build_registry
        from app.methods.coop_swap import CoopSwap
        import tempfile
        nbdir=str(Path(__file__).resolve().parents[2]/"model")
        reg=build_registry(nbdir)
        # 크기 제한 Gurobi 에서도 돌도록 작은 인스턴스 (적하 rehandle 많고 트럭이 몰려 순서 교환 여지가 있게)
        common=dict(objective="truck_wait",draw_notebook_figure=False,time_limit=30,threads=2,
                    ld_lookahead_min=60)
        for seed in (3,4,9):
            inst=generate(seed=seed,n_ds=2,n_ld=3,n_gi=1,n_go=2,rh_prob=1,rh_max=2,sc_gap=60,lc_gap=80)
            co=self.solve(reg["coop"],inst,**common)
            k0=self.solve(reg["coop_swap"],inst,swap_window=0,**common)
            k2=self.solve(reg["coop_swap"],inst,swap_window=2,**common)
            self.assertEqual(co.status,"OPTIMAL"); self.assertEqual(k0.status,"OPTIMAL"); self.assertEqual(k2.status,"OPTIMAL")
            self.assertAlmostEqual(k0.objective,co.objective,places=4)
            self.assertEqual(k0.metrics["n_swaps"],0)
            self.assertLessEqual(k2.objective,co.objective+1e-6)
            self.assertEqual(k2.metrics["swap_fixed_types"],[])          # 기본: 고정 없음
            self.assertIn("n_swaps_ld",k2.metrics)
            # 적하끼리 고정을 켜면: 적하 순서 유지, 고정 없음(기본)이 같거나 좋음
            k2f=self.solve(reg["coop_swap"],inst,swap_window=2,swap_fixed_ld=True,**common)
            self.assertEqual(k2f.status,"OPTIMAL")
            self.assertEqual(k2f.metrics["swap_fixed_types"],["LD"]); self.assertEqual(k2f.metrics["n_swaps_ld"],0)
            self.assertLessEqual(k2.objective,k2f.objective+1e-6)
            self.assertLessEqual(k2f.objective,co.objective+1e-6)
            # 독립 검사: 노트북 제약을 swap 허용으로
            tasks,_,prec=tasks_of(inst,True,3600)
            for res,fixed in ((k2,()),(k2f,("LD",))):
                seqs={c:[e.task for e in sorted(res.schedule,key=lambda e:e.start) if e.crane==c] for c in ("SC","LC")}
                starts={e.task:e.start for e in res.schedule}
                self.assertEqual(verify(inst,tasks,seqs,prec,starts,True,{"fixed":fixed,"window":2}),[],(seed,fixed))
            lds=[e.task for e in sorted(k2f.schedule,key=lambda e:e.start) if e.job_type=="LD" and e.kind=="main"]
            self.assertEqual(lds,[j.id for j in inst.seq_sc if j.type=="LD"])
            # 해를 보완 ver 노트북에 고정 → 같은 목적값
            adapter=CoopSwap(nbdir)
            with tempfile.NamedTemporaryFile(suffix=".log") as f,contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
                outcome=nbrunner.execute_cells(adapter.build_cells(inst,dict(common,swap_window=2),f.name)[:-1])
                self.assertTrue(outcome.ok,outcome.error)
                ns=outcome.namespace; model=ns["model"]
                for e in k2.schedule:
                    ns["s"][e.task].LB=ns["s"][e.task].UB=e.start
                    if e.kind=="RH":
                        for c in ns["cand"][e.task]:
                            ns["x"][e.task,c].LB=ns["x"][e.task,c].UB=int(c==e.crane)
                ns["makespan"].LB=ns["makespan"].UB=k2.makespan
                model.Params.OutputFlag=0; model.Params.TimeLimit=10
                model.optimize()
                self.assertGreater(model.SolCount,0,(seed,model.Status))
                self.assertAlmostEqual(model.ObjVal,k2.objective,places=4)
                model.dispose()
            # 교환만 (지원 없음): 지원 0 · 협업 K=0(지원 있음)과는 다른 축
            only=self.solve(reg["coop_swap"],inst,swap_window=2,allow_assist=False,**common)
            self.assertTrue(only.feasible)
            self.assertFalse(any(e.assisted for e in only.schedule))
            # 롤링판: 제약 통과 (기본 고정 없음) · 적하끼리 고정을 켜면 적하 순서 유지
            r=self.solve(reg["rolling_coop_swap"],inst,objective="truck_wait",agv_info_min=60,freeze_tasks=1,
                         draw_notebook_figure=False,time_limit=10,threads=2,swap_window=2)
            self.assertTrue(r.feasible,(seed,r.error))
            self.assertIn("n_swaps",r.metrics); self.assertIn("n_swaps_ld",r.metrics)
            rf=self.solve(reg["rolling_coop_swap"],inst,objective="truck_wait",agv_info_min=60,freeze_tasks=1,
                          draw_notebook_figure=False,time_limit=10,threads=2,swap_window=2,swap_fixed_ld=True)
            self.assertTrue(rf.feasible,(seed,rf.error))
            lds=[e.task for e in sorted(rf.schedule,key=lambda e:e.start) if e.job_type=="LD" and e.kind=="main"]
            self.assertEqual(lds,[j.id for j in inst.seq_sc if j.type=="LD"])
            self.assertEqual(rf.metrics["n_swaps_ld"],0)

    def test_swap_locked(self):
        """보완 ver SWAP_LOCKED (롤링용): 고정한 본 작업은 어떤 작업과도 순서를 바꾸지 않는다.
        (롤링에서 원래 크레인이 rehandle 을 시작한 본 작업을 고정 → (11′) 검사 실패(ERROR) 방지)"""
        from app.generator import generate
        from app.registry import build_registry
        reg=build_registry(str(Path(__file__).resolve().parents[2]/"model"))
        common=dict(objective="truck_wait",draw_notebook_figure=False,time_limit=30,threads=2)
        checked=0
        for seed in (2,5):
            inst=generate(seed=seed,n_ds=2,n_ld=3,n_gi=2,n_go=3,rh_prob=1,rh_max=2,sc_gap=60,lc_gap=80,arrival="burst",burst_size=3)
            free=self.solve(reg["coop_swap"],inst,swap_window=2,**common)
            self.assertEqual(free.status,"OPTIMAL")
            moved=sorted({t for pr in free.metrics["swapped_pairs"] for t in pr})
            self.assertTrue(moved,seed)
            lk=moved[0]
            r=self.solve(reg["coop_swap"],inst,swap_window=2,_swap_locked=(lk,),**common)
            self.assertEqual(r.status,"OPTIMAL")
            self.assertNotIn(lk,{t for pr in r.metrics["swapped_pairs"] for t in pr},seed)
            self.assertGreaterEqual(r.objective,free.objective-1e-6)       # 제약이 늘었으니 같거나 나쁨
            tasks,_,prec=tasks_of(inst,True,3600)
            seqs={c:[e.task for e in sorted(r.schedule,key=lambda e:e.start) if e.crane==c] for c in ("SC","LC")}
            starts={e.task:e.start for e in r.schedule}
            self.assertEqual(verify(inst,tasks,seqs,prec,starts,True,{"fixed":(),"window":2}),[],seed)
            checked+=1
        self.assertEqual(checked,2)

    def _with_bk(self, seed):
        """작은 인스턴스에 크레인을 쓸 수 없는 시간(BK) 을 크레인마다 둘씩 끼워 넣는다 (실제 기록처럼 시작 시각 순서 자리)."""
        inst=generate(seed=seed,n_ds=2,n_ld=3,n_gi=1,n_go=2,rh_prob=1,rh_max=2,sc_gap=60,lc_gap=80)
        n1=inst.block.n_bay+1
        sc=list(inst.seq_sc); lc=list(inst.seq_lc)
        sc.insert(1,Job("BK_1","BK",5,a=30,to=12,p=40)); sc.insert(4,Job("BK_2","BK",9,a=150,to=0,p=30))
        lc.insert(1,Job("BK_3","BK",n1,a=20,to=25,p=35)); lc.insert(3,Job("BK_4","BK",20,a=200,to=22,p=25))
        inst.seq_sc, inst.seq_lc = sc, lc
        return inst

    def test_blocked_time(self):
        """BK (크레인을 쓸 수 없는 시간): 실제 시작 이후 · 정해진 자리 · 트럭 대기 없음 · 상대 크레인 간섭 없음.
        규칙 LS · 교환판 · 롤링 모두 제약 통과, BK 는 교환하지 않음, JSON 왕복, MIP(있으면) ≤ 규칙 LS."""
        from app.registry import build_registry
        from app.methods.rules import objective, conflict
        reg=build_registry(str(Path(__file__).resolve().parents[2]/"model"))
        for seed in (1,2,3):
            inst=self._with_bk(seed)
            self.assertEqual(validate(inst)["errors"],[])
            back=Instance.from_dict(inst.to_dict())
            self.assertEqual([(j.id,j.to,j.p) for j in back.jobs()],[(j.id,j.to,j.p) for j in inst.jobs()])
            self.assertNotIn("to",Instance.from_dict(default_instance().to_dict()).to_dict()["seq_sc"][0])
            tasks,seqs,prec=tasks_of(inst,True,3600.0)
            self.assertEqual(tasks["BK_1"].duration,40); self.assertEqual((tasks["BK_3"].o,tasks["BK_3"].d),(inst.block.n_bay+1,25))
            self.assertFalse(conflict(tasks["BK_1"],tasks["GO_1"],"SC",inst.params))
            for key,opt in (("rule_ls",{}),("rule_ls_swap",{"swap_window":2}),("rolling_rule_ls",{"agv_info_min":60}),
                            ("rolling_nohelp",{"agv_info_min":60})):
                r=self.solve(reg[key],inst,objective="truck_wait",time_limit=3,draw_notebook_figure=False,**opt)
                self.assertTrue(r.feasible,(seed,key,r.error))
                bk=[e for e in r.schedule if e.kind=="BK"]
                self.assertEqual(len(bk),4,(seed,key))
                for e in bk:
                    self.assertGreaterEqual(e.start+1e-7,e.ready,(seed,key,e.task))
                self.assertEqual(r.metrics["n_jobs"],inst.num_jobs()-4)       # BK 는 트럭 작업이 아님
                for c,want in (("SC",["BK_1","BK_2"]),("LC",["BK_3","BK_4"])):
                    seq=[e.task for e in sorted(r.schedule,key=lambda e:(e.start,e.end)) if e.crane==c and e.kind!="RH"]
                    pos={t:k for k,t in enumerate(seq)}
                    orig=[j.id for j in (inst.seq_sc if c=="SC" else inst.seq_lc)]
                    for b in want:                                              # BK 앞뒤의 본 작업 집합이 그대로 (자리 고정)
                        k=orig.index(b)
                        self.assertEqual(set(seq[:pos[b]]),set(orig[:k]),(seed,key,b))
            try:
                import gurobipy  # noqa: F401
            except ImportError:
                continue
            common=dict(objective="truck_wait",draw_notebook_figure=False,time_limit=60,threads=2,mip_gap=0.0)
            ls=self.solve(reg["rule_ls"],inst,objective="truck_wait",time_limit=5,draw_notebook_figure=False)
            for key,opt in (("coop",{}),("coop_swap",{"swap_window":2}),("baseline",{})):
                r=self.solve(reg[key],inst,**common,**opt)
                self.assertEqual(r.status,"OPTIMAL",(seed,key,r.error))
                for e in r.schedule:
                    if e.kind=="BK":
                        self.assertGreaterEqual(e.start+1e-6,e.ready,(seed,key,e.task))
                if key=="coop":
                    self.assertLessEqual(r.objective,ls.objective+1e-6,seed)

    def test_bk_modes(self):
        """데이터 한 벌 (2026-11-26): without_bk = 같은 인스턴스에서 BK 만 뺌. 서버 실행 계획 · 결과 key (coop@bk · coop@main),
        BK 없는 인스턴스는 예전과 같은 key. 같은 모드끼리만 비교 (MIP 대비 값). run_rolling 은 BK 를 트럭 대기에 넣지 않음."""
        import tempfile, time as _t
        from app.server import run_plan, JobManager
        from app.registry import build_registry
        from app.storage import Storage
        inst=self._with_bk(1)
        main=inst.without_bk()
        self.assertEqual(main.num_blocked(),0); self.assertEqual(inst.num_blocked(),4)
        self.assertEqual([j.id for j in main.jobs()],[j.id for j in inst.jobs() if j.type!="BK"])
        self.assertEqual(main.block,inst.block); self.assertEqual(main.meta.get("bk_removed"),4)
        self.assertEqual(inst.num_blocked(),4)                       # 원본은 그대로
        self.assertEqual([p["rkey"] for p in run_plan(["rule_ls","coop"],inst,"both")],
                         ["rule_ls@bk","coop@bk","rule_ls@main","coop@main"])
        self.assertEqual([p["rkey"] for p in run_plan(["rule_ls"],inst,None)],["rule_ls@bk"])
        self.assertEqual([p["rkey"] for p in run_plan(["rule_ls"],inst,"main")],["rule_ls@main"])
        self.assertEqual([p["rkey"] for p in run_plan(["rule_ls"],main,"both")],["rule_ls"])
        reg=build_registry(str(Path(__file__).resolve().parents[2]/"model"))
        with tempfile.TemporaryDirectory() as d:
            jm=JobManager(reg,Storage(d))
            rid=jm.start({"instance":inst.to_dict(),"methods":["rule_ls","rolling_nohelp"],"bk_mode":"both",
                          "options":{"rule_ls":{"time_limit":2,"draw_notebook_figure":False},
                                     "rolling_nohelp":{"draw_notebook_figure":False}}})
            for _ in range(600):
                if jm.jobs[rid]["status"] not in ("queued","running"): break
                _t.sleep(0.1)
            rs={r["method"]:r for r in jm.jobs[rid]["results"]}
            self.assertEqual(sorted(rs),["rolling_nohelp@bk","rolling_nohelp@main","rule_ls@bk","rule_ls@main"])
            for k,r in rs.items():
                self.assertEqual(r["base_method"],k.split("@")[0]); self.assertEqual(r["variant"],k.split("@")[1])
                self.assertEqual(r["n_blocked"],4 if k.endswith("@bk") else 0)
                self.assertEqual(any(e["kind"]=="BK" for e in r["schedule"]),k.endswith("@bk"),k)
            direct=self.solve(reg["rule_ls"],main,objective="truck_wait",time_limit=2,draw_notebook_figure=False)
            self.assertAlmostEqual(rs["rule_ls@main"]["objective"],direct.objective,6)
            rec=jm.jobs[rid]["record"]; self.assertEqual(rec["bk_mode"],"both")
            self.assertIn("rule_ls@main",Storage(d).runs_csv())
        # run_rolling: BK 는 트럭 대기 합(wait_sum)에 안 들어감 → 목적값(트럭 대기)과 같음
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"experiments"))
        import run_rolling as rr
        a=argparse.Namespace(objective="truck_wait",rolling_total=0,plan_jobs=12,freeze=1,freeze_window=5,no_warm_start=False,
                             replan_time=10,mip_time=60,threads=1,rls_time=2,rls_replan_time=1,swap_window=2,swap_fixed_ld=False,
                             swap_fixed_ds=False,agv_info="60",replan="event",bk="both")
        rows,_=rr.process_instance(reg,a,["roll_nohelp","full_nohelp"],"x",{"cond":"t"},inst)
        self.assertEqual(sorted({r["bk"] for r in rows}),["BK 포함","본 작업만"])
        for r in rows:
            self.assertAlmostEqual(r["wait_sum"],r["objective"],delta=1.0)

    def test_registry_lineup(self):
        """웹 비교 모델 11개 (2026-11-26 정리): Window–Slack 없음, 규칙 LS 초기해 옵션 없음."""
        from app.registry import build_registry
        reg=build_registry(str(Path(__file__).resolve().parents[2]/"model"))
        self.assertEqual(list(reg),["baseline","coop","coop_swap","rule_ls","rule_ls_swap",
                                    "rolling_baseline","rolling_nohelp","rolling_coop","rolling_coop_swap",
                                    "rolling_rule_ls","rolling_rule_ls_swap"])
        self.assertNotIn("init_v2",reg["rule_ls"].options)
        self.assertFalse(any("window" in k for k in reg))

    def test_rule_ls(self):
        """규칙 기반 지역탐색: 노트북 제약(교환 규칙 포함) 통과 · 무지원보다 같거나 좋음 · 협업 MIP 최적과 가까움(≤ 5 %) ·
        교환판은 원래 순서 K칸 규칙을 지킴 · 지원을 끄면 넘긴 rehandle 0 · 롤링판도 제약 통과."""
        from app.generator import generate
        from app.registry import build_registry
        reg=build_registry(str(Path(__file__).resolve().parents[2]/"model"))
        common=dict(objective="truck_wait",draw_notebook_figure=False)
        for seed in (1,2,4):
            inst=generate(seed=seed,n_ds=2,n_ld=3,n_gi=2,n_go=3,rh_prob=1,rh_max=2,sc_gap=60,lc_gap=80,arrival="burst",burst_size=3)
            ls=self.solve(reg["rule_ls"],inst,time_limit=20,**common)
            self.assertEqual(ls.status,"HEURISTIC",(seed,ls.error))
            self.assertLessEqual(ls.objective,ls.metrics["no_help_objective"]+1e-6)
            co=self.solve(reg["coop"],inst,time_limit=60,threads=2,mip_gap=0.0,**common)
            self.assertLessEqual(ls.objective,co.objective*1.05+1e-6,seed)
            self.assertEqual(ls.metrics["n_swaps"],0)
            sw=self.solve(reg["rule_ls_swap"],inst,time_limit=20,swap_window=2,**common)
            self.assertEqual(sw.status,"HEURISTIC",(seed,sw.error))
            cs=self.solve(reg["coop_swap"],inst,time_limit=60,threads=2,mip_gap=0.0,swap_window=2,**common)
            self.assertLessEqual(sw.objective,cs.objective*1.05+1e-6,seed)
            self.assertGreaterEqual(sw.objective,cs.objective-1e-6)            # MIP 최적보다 좋을 수 없음
            only=self.solve(reg["rule_ls_swap"],inst,time_limit=10,swap_window=2,allow_assist=False,**common)
            self.assertEqual(only.status,"HEURISTIC"); self.assertEqual(only.metrics.get("n_assisted",0),0)
            fx=self.solve(reg["rule_ls_swap"],inst,time_limit=10,swap_window=2,swap_fixed_ld=True,**common)
            self.assertEqual(fx.metrics["n_swaps_ld"],0)
        inst=generate(seed=3,n_ds=2,n_ld=3,n_gi=1,n_go=2,rh_prob=1,rh_max=2,sc_gap=60,lc_gap=80)
        for key in ("rolling_rule_ls","rolling_rule_ls_swap"):
            r=self.solve(reg[key],inst,objective="truck_wait",agv_info_min=60,draw_notebook_figure=False,time_limit=5)
            self.assertTrue(r.feasible,(key,r.error))

    def test_default_options(self):
        """기본값: 적하 rehandle 은 AGV 도착 60분 전부터 (H 하나, 2026-11-26 켜고 끄는 옵션 삭제) · 보완 ver 는 고정 유형 없음."""
        from app.methods.coop import CoopRehandle, ld_lookahead_seconds
        from app.methods.coop_swap import CoopSwap, swap_fixed_types
        from app.methods.rules import AssistRule
        self.assertEqual(ld_lookahead_seconds({}),3600.0)
        self.assertEqual(ld_lookahead_seconds({"ld_known":False}),0.0)      # 예전 저장 옵션 = AGV 도착 뒤
        self.assertEqual(ld_lookahead_seconds({"ld_lookahead_min":0}),0.0)
        for cls in (CoopRehandle,RuleLocalSearch,AssistRule):
            self.assertNotIn("rh_after_arrival",cls.options,cls)
            self.assertNotIn("ld_known",cls.options,cls)
            self.assertEqual(cls.options["ld_lookahead_min"]["default"],60,cls)
        self.assertIs(CoopSwap.options["swap_fixed_ld"]["default"],False)
        self.assertEqual(swap_fixed_types({}),())
        self.assertEqual(swap_fixed_types({"swap_fixed_ld":True,"swap_fixed_ds":True}),("LD","DS"))
        opts={k:v["default"] for k,v in CoopRehandle.options.items()}
        sw=CoopRehandle.__new__(CoopRehandle).switches(opts)
        self.assertEqual(sw["LD_LOOKAHEAD"],"3600.0")
        self.assertNotIn("RH_AFTER_ARRIVAL",sw)
        inst=generate(seed=3,n_ds=2,n_ld=3,n_gi=1,n_go=2,rh_prob=1,rh_max=2,sc_gap=60,lc_gap=80)
        r=self.solve(AssistRule(),inst,objective="truck_wait",draw_notebook_figure=False,time_limit=5)
        self.assertEqual(r.metrics.get("ld_lookahead"),3600.0)

    def test_verify_swap_rules(self):
        """rules.verify: swap=None 이면 순서가 바뀌면 오류, swap 허용이면 통과, 적하끼리 뒤바뀌면 오류, 창 밖이면 오류."""
        inst=Instance(id="t",name="t",seq_sc=[Job("DS_1","DS",10),Job("LD_1","LD",20),Job("LD_2","LD",30),Job("DS_2","DS",5)],seq_lc=[])
        tasks,_,prec=tasks_of(inst,True,None)
        def sched(order):
            st,t={},0.0
            for k in order:
                st[k]=t; t+=tasks[k].duration+200
            return {"SC":list(order),"LC":[]},st
        seqs,st=sched(["LD_1","DS_1","LD_2","DS_2"])
        self.assertIn("main sequence SC",verify(inst,tasks,seqs,prec,st,True))
        self.assertEqual([e for e in verify(inst,tasks,seqs,prec,st,True,{"fixed":("LD",),"window":1}) if "sequence" in e or "order" in e or "window" in e],[])
        seqs,st=sched(["DS_1","LD_2","LD_1","DS_2"])
        self.assertTrue(any(e.startswith("fixed order") for e in verify(inst,tasks,seqs,prec,st,True,{"fixed":("LD",),"window":2})))
        seqs,st=sched(["DS_2","DS_1","LD_1","LD_2"])
        self.assertTrue(any(e.startswith("swap window") for e in verify(inst,tasks,seqs,prec,st,True,{"fixed":("LD",),"window":1})))

    def test_real_sets_files_only(self):
        """실데이터 세트(real2026_*)는 정의로 못 만들고 파일로만: 파일이 없으면 빈 목록 + 안내, make_instance_sets 는 건드리지 않음."""
        import tempfile
        from app.instance_sets import load_set, build_set, SETS
        for name in ("real2026_3h","real2026_5h","exp2026_3h","exp2026_5h"):
            self.assertTrue(SETS[name].get("files_only"))
            self.assertEqual(build_set(name),[])
            with tempfile.TemporaryDirectory() as d:
                out=load_set(name,d)
                self.assertEqual(out["rows"],[]); self.assertEqual(out["instances"],{})
                self.assertIn("rsync",out["note"])

if __name__=="__main__": unittest.main()
