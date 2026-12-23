"""Single-machine, sequential, rotating-order benchmark. Run from project directory."""
import os,sys,platform,gc,json,datetime
from pathlib import Path
from time import perf_counter as clock
for key in ['OMP_NUM_THREADS','MKL_NUM_THREADS','OPENBLAS_NUM_THREADS','NUMEXPR_NUM_THREADS']:
    os.environ[key]='1'
sys.path[:0]=['baseline_src','.baseline_deps']
import lacam_first,pycam,numpy,loguru,deadline_method
from unified_metrics import table,read,digest
from mapf import Grid,read_scenario,validate,BudgetExpired
def stamp():return datetime.datetime.now().astimezone().isoformat()
def run(c,alg):
    gc.collect()
    m=Path('data')/c['map']; s=Path('data')/c['scenario']
    n,z,b=int(c['agents']),int(c['seed']),int(c['seconds'])
    grid=Grid.read(m)
    a,g=read_scenario(s,grid,n,m.name)
    paths=first=None
    log={}
    if alg=='dbcar':
        start=clock()
        res=deadline_method.solve(grid,a,g,seed=z,seconds=b,**cfg['solver'])
        elapsed=clock()-start
        paths=res.pop('paths');first=res['first_solution_seconds'];log=res
    elif alg=='lacam':
        log=dict(trace=[],attempts=0,revisits=0,configs=1)
        start=log['start']=clock()
        try:
            paths=lacam_first.solve(grid,a,g,z,start+b,log)
            if paths:first=clock()-start
        except BudgetExpired:pass
        elapsed=clock()-start
        del log['start']
    else:
        G=pycam.get_grid(m);A,B=pycam.get_scenario(s,n)
        assert [y*grid.width+x for y,x in A]==a and [y*grid.width+x for y,x in B]==g
        assert {(y*grid.width+x) for y,x in numpy.argwhere(G)}==set(grid.free)
        solver=pycam.LaCAM(generator=alg)
        events=[]
        def info(level,msg):
            nonlocal first
            t=clock()-start
            if msg.startswith('initial solution found'):first=t
            if level<=2:events.append([t,msg])
        solver.info=info
        start=clock()
        seq=solver.solve(grid=G,starts=A,goals=B,seed=z,time_limit_ms=b*1000,flg_star=True,verbose=2)
        elapsed=clock()-start
        if seq:paths=[[int(y*grid.width+x) for y,x in traj] for traj in zip(*seq)]
        log=dict(events=events)
        del solver
    check=validate(grid,a,g,paths) if paths else None
    return dict(case=c,algorithm=alg,finished=stamp(),runtime_s=elapsed,first_s=first,validation=check,paths=paths,log=log)
if __name__=='__main__':
    if not __debug__:raise RuntimeError('Enable checks')
    # Preload NumPy random machinery only, no tasks or distances cached.
    numpy.random.default_rng(0)
    cfg=read(Path('configs/unified_50_100.json'))
    cases=table(Path('results/dbcar_compare/instances.csv'))
    assert len(cases)==36 and cfg['solver']['enhanced']
    out=Path(sys.argv[1])
    out.mkdir(parents=True,exist_ok=False)
    files=[Path(f) for f in ['fair_run.py','mapf.py','initial_solution.py','deadline_method.py','optimized_repair.py','configs/unified_50_100.json','results/dbcar_compare/instances.csv']]+list(Path('baseline_src').rglob('*.py'))+sorted({Path('data')/c[k] for c in cases for k in ['map','scenario']})
    order=['dbcar','lacam','pibt','pibt_swap']
    meta=dict(start=stamp(),python=platform.python_version(),cpu=platform.processor(),system=platform.platform(),numpy=numpy.__version__,loguru=loguru.__version__,threads=1,order=order,hashes={str(p):digest(p) for p in files})
    (out/'environment.json').write_text(json.dumps(meta,indent=2))
    for i,c in enumerate(cases):
        for alg in order[i%4:]+order[:i%4]:
            d=run(c,alg)
            (out/f'{i:02}_{alg}.json').write_text(json.dumps(d))
            print(i,alg,d['first_s'],round(d['runtime_s'],4),flush=True)
    (out/'finished.txt').write_text(stamp())

