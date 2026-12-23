"""LaCAM course reproduction v1.0. Run from this directory."""
import csv,json,random,platform,sys,time
from pathlib import Path
from collections import deque
from time import perf_counter as clock
from mapf import Grid,read_scenario,metrics,validate,check_time,BudgetExpired
DATA=Path('MAPF_shared_data/data')
maps=sorted(DATA.glob('*.map'))
def write(path,rows):
    with open(path,'w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

def manifest():
    return [dict(case_id=f'{m.stem}_scen{s}_n{n}_seed{k}',map=m.name,
                 scenario=f'{m.stem}-random-{s}.scen',agents=n,seed=k,seconds=5)
            for m in maps for s in (21,22) for n in (50,100) for k in range(3)]

def successor(q,order,prefix,adj,D,rng):
    now={v:i for i,v in enumerate(q)}
    reserved={}
    nxt=[None]*len(q)
    for i,v in zip(order,prefix):
        j=now.get(v)
        if v in reserved or (j is not None and nxt[j]==q[i]): return None
        reserved[v]=i
        nxt[i]=v
    def pibt(i):
        for v in sorted(adj[q[i]],key=lambda v:(D[i].get(v,float('inf')),rng.random())):
            if v in reserved: continue
            j=now.get(v)
            if j is not None and nxt[j]==q[i]: continue
            nxt[i]=v
            reserved[v]=i
            # A failed child reserves its own cell, overwriting our tentative claim.
            if j is None or j==i or nxt[j] is not None or pibt(j): return True
        nxt[i]=q[i]
        reserved[q[i]]=i
        return False
    for i in order:
        if nxt[i] is None and not pibt(i): return None
    return tuple(nxt)

def solve(grid,a,b,seed,end,log):
    rng=random.Random(seed)
    adj={v:(v,*grid.neighbors(v)) for v in grid.free}
    D=[grid.distances(v,end) for v in b]
    a,b=tuple(a),tuple(b)
    n=len(a)
    # Priorities scaled by n to avoid floating point drift.
    initial=[d[v] for v,d in zip(a,D)]
    log.update(lb=max(initial),bfs_end=clock()-log['start'])
    seen={}
    stack=[]
    def add(q,parent,p,depth):
        order=sorted(range(n),key=p.__getitem__,reverse=True)
        seen[q]=(parent,p,depth,order,deque([()]))
        stack.append(q)
        if len(seen)==1 or len(seen)%10==0 or q==b:
            log['trace'].append([len(seen),depth,sum(x!=y for x,y in zip(q,b)),clock()-log['start']])
    add(a,None,initial,0)
    while stack:
        check_time(end)
        q=stack[-1]
        parent,p,depth,order,queue=seen[q]
        if q==b:
            seq=[]
            while q is not None:
                seq.append(q)
                q=seen[q][0]
            return [list(path) for path in zip(*reversed(seq))]
        if not queue:
            stack.pop()
            continue
        prefix=queue.popleft()
        log['attempts']+=1
        if len(prefix)<n:
            moves=list(adj[q[order[len(prefix)]]])
            rng.shuffle(moves)
            queue.extend(prefix+(v,) for v in moves)
        new=successor(q,order,prefix,adj,D,rng)
        if new is None: continue
        if new in seen:
            stack.append(new)
            log['revisits']+=1
        else:
            add(new,q,[x+n if v!=g else x%n for x,v,g in zip(p,new,b)],depth+1)
            log['configs']=len(seen)
    return None

def inputs(c):
    grid=Grid.read(DATA/c['map'])
    return grid,*read_scenario(DATA/c['scenario'],grid,int(c['agents']),c['map'])

def batch(out):
    out.mkdir(exist_ok=False)
    (out/'paths').mkdir()
    rows=[]
    cases=manifest()
    assert len(cases)==36
    write(out/'instances.csv',cases)
    for c in cases:
        grid,a,b=inputs(c)
        log=dict(trace=[],attempts=0,revisits=0,configs=1)
        first=None
        start=log['start']=clock()
        end=start+c['seconds']
        try:
            paths=solve(grid,a,b,c['seed'],end,log)
            check_time(end)
            if paths:
                first=clock()-start
                assert validate(grid,a,b,paths)['valid']
                check_time(end)
            status='solved' if paths else 'exhausted'
        except BudgetExpired:
            paths=first=None
            status='timeout'
        elapsed=clock()-start
        del log['start']
        replay=validate(grid,a,b,paths) if paths else dict(valid=False)
        u,s=metrics(paths) if paths else (None,None)
        file='paths/'+c['case_id']+'.json'
        row=dict(case_id=c['case_id'],algorithm='LaCAM',status=status,valid=replay['valid'],
            makespan=u,soc=s,first_solution_seconds=first,solve_seconds=elapsed,
            hardware=platform.processor(),language='Python '+platform.python_version(),threads=1,
            paths_file=file,notes='Python v1.0 / PIBT / first feasible')
        rows.append(row)
        (out/file).write_text(json.dumps(dict(case=c,result=dict(**row,paths=paths),log=log,replay=replay)))
        print(c['case_id'],u,round(elapsed,4),flush=True)
    write(out/'baseline_results.csv',rows)
if __name__=='__main__': batch(Path(sys.argv[1] if len(sys.argv)>1 else 'rerun'))
