"""New diagnostics only. Run from the project root, never overwrite prior runs."""
import argparse,csv,hashlib,json,platform,random,sys
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
import deadline_method as dm
from mapf import Grid,read_scenario,validate,metrics

STUDY=Path("results/enhanced_ablation_sensitivity")
def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def run(job):
    folder,name,sc,n,seed,budget,mode,initial=job
    m=Path("data")/(name+".map")
    s=Path("data")/(name+f"-random-{sc}.scen")
    grid=Grid.read(m)
    starts,goals=read_scenario(s,grid,n,m.name)
    orig_select,orig_repair=dm.select_neighborhood,dm.fast_repair
    def partial(paths,critical,k,scores,rng):
        full=orig_select(paths,critical,k,scores,rng)
        if len(critical)<2 or len(full)==len(paths):
            return full
        # Keep one critical robot, fill remaining slots using the same blocker ranking.
        others=orig_select(paths,critical,len(paths),scores,random.Random(rng.getrandbits(64)))
        keep=rng.choice(list(critical))
        return [keep]+others[len(critical):len(critical)+len(full)-1]
    def guarded(g,st,go,dist,paths,subset,horizon,*args):
        # A frozen path finishing after H is a certificate of infeasibility.
        if any(metrics([p])[0]>horizon for i,p in enumerate(paths) if i not in subset):
            return None
        return orig_repair(g,st,go,dist,paths,subset,horizon,*args)
    if mode=="one":
        dm.select_neighborhood=partial
        dm.fast_repair=guarded
    try:
        result=dm.solve(grid,starts,goals,seconds=budget,seed=seed,enhanced=True,
                        initial_paths=json.loads(initial.read_text()) if initial else None)
    finally:
        dm.select_neighborhood,dm.fast_repair=orig_select,orig_repair
    paths=result["paths"]
    if paths:
        assert validate(grid,starts,goals,paths)["valid"]
    u,soc=metrics(paths) if paths else (None,None)
    ev=[e for e in result["iterations"] if "subset" in e]
    misses=sum(not set(e["critical"]).issubset(e["subset"]) for e in ev)
    stats=result.get("initialization_stats",{})
    row=dict(map=name,scene=sc,n=n,seed=seed,budget=budget,mode=mode,status=result["status"],
             first=result["first_solution_seconds"],time=result["solve_seconds"],lb=result["lower_bound"],
             initial=result.get("initial_quality",[None])[0],u=u,soc=soc,selected=stats.get("selected"),
             restarts=stats.get("joint_restarts"),iterations=len(ev),multi=sum(len(e["critical"])>1 for e in ev),
             excluded=misses,drops=sum(e["new_quality"][0]<e["old_quality"][0] for e in ev),
             initial_sha=sha(initial) if initial else None)
    dest=folder/f"{name}_{sc}_{n}_{seed}_{budget}_{mode}.json"
    dest.write_text(json.dumps(dict(summary=row,result=result,inputs={str(p):sha(p) for p in [m,s]})))
    print(dest.stem,u,flush=True)
    return row

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("kind",choices=["budget","critical"])
    ap.add_argument("folder",type=Path)
    ap.add_argument("--workers",type=int,default=1)
    a=ap.parse_args()
    a.folder.mkdir(parents=True,exist_ok=False)
    jobs=[]
    if a.kind=="budget":
        for b in [1,3,5,10,20]:
            for name,n in [("random-32-32-20",250),("room-32-32-4",160)]:
                for sc in [21,22]:
                    for seed in range(3):
                        jobs.append((a.folder,name,sc,n,seed,b,"budget",None))
        random.Random(2026).shuffle(jobs)
    else:
        for p in sorted(STUDY.glob("*_initial.json")):
            prefix=p.stem[:-8]
            d=json.loads((STUDY/(prefix+"_enhanced.json")).read_text())
            r=d["result"]
            if not r or r["initial_quality"][0]<=r["lower_bound"]:
                continue
            name,sc,n,seed=prefix.split("_")
            modes=["all","one"]
            if len(jobs)//2%2:
                modes.reverse()
            for mode in modes:
                jobs.append((a.folder,name,int(sc),int(n),int(seed),2,mode,p))
    meta=dict(python=sys.version,platform=platform.platform(),cpu=platform.processor(),workers=a.workers,
              sources={p:sha(p) for p in ["additional_runs.py","deadline_method.py","mapf.py","initial_solution.py","optimized_repair.py"]},
              jobs=[list(j[1:7]) for j in jobs])
    (a.folder/"manifest.json").write_text(json.dumps(meta,indent=2))
    with ProcessPoolExecutor(max_workers=a.workers) as pool:
        rows=list(pool.map(run,jobs))
    with (a.folder/"runs.csv").open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)
if __name__=="__main__":
    main()
