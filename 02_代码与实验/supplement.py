"""Recheck the new runs, aggregate the frozen runs, and export auditable tables."""
from pathlib import Path
from collections import Counter,defaultdict
import csv,json,statistics as st
from additional_runs import sha,STUDY
from mapf import Grid,metrics,validate,read_scenario
from deadline_method import quality

base=Path("results")
out=base/"supplement"
out.mkdir(exist_ok=True)
def dump(name,rows):
    with (out/(name+".csv")).open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)
def read(p):
    return json.loads(p.read_text(encoding="utf-8"))
def mean(x):
    return round(st.mean(x),5) if x else None
def sd(x):
    return round(st.stdev(x),5) if len(x)>1 else None
def check(kind):
    folder=base/kind
    meta=read(folder/"manifest.json")
    assert all(sha(p)==h for p,h in meta["sources"].items())
    jobs=Counter(tuple(j) for j in meta["jobs"])
    rows=[]
    for p in sorted(folder.glob("*_*.json")):
        d=read(p)
        x,r=d["summary"],d["result"]
        assert all(sha(p)==h for p,h in d["inputs"].items())
        m,sc,n,z,b,v=[x[k] for k in ("map","scene","n","seed","budget","mode")]
        jobs[m,sc,n,z,b,v]-=1
        grid=Grid.read(Path("data")/(m+".map"))
        starts,goals=read_scenario(Path("data")/f"{m}-random-{sc}.scen",grid,n,m+".map")
        assert r["status"]==x["status"]
        if r["paths"]:
            assert validate(grid,starts,goals,r["paths"])["valid"]
            assert metrics(r["paths"])==(x["u"],x["soc"]) and x["u"]>=x["lb"]
            q=[tuple(e["quality"]) for e in r["history"]]
            assert quality(r["paths"])==q[-1] and all(a>b for a,b in zip(q,q[1:]))
        else:
            assert x["status"]=="timeout" and x["u"] is None and not r["history"]
        if kind=="critical":
            ip=STUDY/f"{m}_{sc}_{n}_{z}_initial.json"
            assert sha(ip)==x["initial_sha"] and quality(read(ip))==q[0]
            assert x["u"] is not None
            for e in r["iterations"]:
                if "subset" not in e:continue
                sub,crit=set(e["subset"]),set(e["critical"])
                assert len(sub)==len(e["subset"])==min(n,max(len(crit),e["requested_size"]))
                assert len(sub & crit)==(1 if v=="one" else len(crit))
                if crit-sub:assert e["old_quality"][0]==e["new_quality"][0]
        rows.append(x)
    assert not any(jobs.values()) and len(rows)==(60 if kind=="budget" else 16)
    with (folder/"runs.csv").open() as f:
        assert sorted([dict((k,'' if v is None else str(v)) for k,v in x.items()) for x in rows],key=str)==sorted(csv.DictReader(f),key=str)
    return rows

def analyze_main():
    groups=defaultdict(list)
    failed=[]; trace=[]; transitions=Counter()
    for p in sorted((base/"main_evaluation").glob("run_*.json")):
        d=read(p); x,r=d["summary"],d["result"]
        groups[x["map"],x["agents"]].append(r)
        if not r["paths"]:
            s=r["initialization_stats"]
            failed.append(dict(file=p.stem,scene=int(x["scenario"][-7:-5]),seed=x["seed"],
                   **{k:s.get(k) for k in ["pp_attempts","last_failed_agent","agent_search_timeouts","joint_restarts","joint_steps","joint_step_failures"]}))
        h=r["history"]
        for a,b in zip(h,h[1:]):
            transitions[next(i for i,(l,t) in enumerate(zip(a["quality"],b["quality"])) if l!=t)]+=1
        for e in h:
            trace.append(dict(file=p.stem,t=e["seconds"],u=e["quality"][0],critical=e["quality"][1],soc=e["quality"][2]))
    assert sum(map(len,groups.values()))==36 and len(failed)==4
    dump("failures",failed);dump("accepted",trace)
    rows=[]
    for (m,n),rs in groups.items():
        g=Grid.read(Path("data")/m);free=len(g.free)
        ok=[r for r in rs if r["paths"]]
        first=[r["first_solution_seconds"] for r in ok]
        rows.append(dict(map=m,n=n,free=free,blocked_pct=round(100*(1-free/(g.width*g.height)),2),
             density_pct=round(100*n/free,2),degree=mean([len(list(g.neighbors(v))) for v in g.free]),
             valid=len(ok),runs=len(rs),first=mean(first),first_sd=sd(first),seconds_all=mean([r["solve_seconds"] for r in rs]),
             iterations_all=mean([len(r["iterations"]) for r in rs]),
             start_lb=sum(r["initial_quality"][0]==r["lower_bound"] for r in ok),
             final_lb=sum(r["history"][-1]["quality"][0]==r["lower_bound"] for r in ok),
             improved=sum(r["history"][-1]["quality"][0]<r["initial_quality"][0] for r in ok)))
    dump("scale",rows)
    print("accepted U/C/SOC",transitions)
    study=list(csv.DictReader((STUDY/"results.csv").open(encoding="utf-8-sig")))
    cases=defaultdict(list)
    for x in study:
        cases[tuple(x[k] for k in ("map","scenario","agents","seed"))].append(x)
    assert len(study)==252 and len(cases)==36
    detail=[]
    for k,group in cases.items():
        assert len(set(x["variant"] for x in group))==7 and len(set(x["initial_sha256"] for x in group))==1
        x=next(x for x in group if x["variant"]=="enhanced")
        r=read(STUDY/("_".join(k)+"_enhanced.json"))["result"]
        detail.append(dict(case="_".join(k),status=x["status"],initial=x["initial_makespan"],final=x["makespan"],
                  active=bool(r and r["initial_quality"][0]>r["lower_bound"]),valid_variants=sum(y["valid"]=="True" for y in group)))
    dump("shared_starts",detail)
    return failed

def analyze_new(failed):
    budget=check("budget")
    rows=[];diag=[]
    for m in sorted(set(x["map"] for x in budget)):
        for b in [1,3,5,10,20]:
            a=[x for x in budget if x["map"]==m and x["budget"]==b]
            assert len({(x["scene"],x["seed"]) for x in a})==len(a)==6
            u=[x["u"] for x in a if x["u"]]
            rows.append(dict(map=m,budget=b,valid=len(u),runs=len(a),mean=mean(u),sd=sd(u),
                first=mean([x["first"] for x in a if x["first"]]),total=mean([x["time"] for x in a]),
                soc=mean([x["soc"] for x in a if x["soc"]]),lb_hits=sum(x["lb"]==x["u"] for x in a)))
    dump("budget_summary",rows)
    for f in failed:
        a=[x for x in budget if x["n"]==250 and x["scene"]==f["scene"] and x["seed"]==f["seed"]]
        assert len(a)==5
        diag.extend(sorted(a,key=lambda x:x["budget"]))
    dump("retries",diag)
    pairs=defaultdict(dict)
    for x in check("critical"):
        pairs[x["scene"],x["n"],x["seed"]][x["mode"]]=x
    rows=[]
    for (sc,n,z),p in pairs.items():
        a,t=p["all"],p["one"]
        assert a["initial_sha"]==t["initial_sha"]
        rows.append(dict(scene=sc,n=n,seed=z,initial=a["initial"],full=a["u"],one=t["u"],
           diff=t["u"]-a["u"],full_iters=a["iterations"],one_iters=t["iterations"],full_multi=a["multi"],
           one_multi=t["multi"],excluded=t["excluded"],full_drops=a["drops"],one_drops=t["drops"]))
    assert len(rows)==8
    dump("paired",rows)
    for v in ["all","one"]:
        a=[p[v] for p in pairs.values()]
        print(v,mean([x["u"]/x["initial"] for x in a]),sd([x["u"]/x["initial"] for x in a]),
              {k:sum(x[k] for x in a) for k in ("iterations","excluded","drops","multi","time")})
if __name__=="__main__":
    if not __debug__:raise RuntimeError("Assertions required")
    analyze_new(analyze_main())
