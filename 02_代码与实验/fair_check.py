"""Check raw same-machine reports against original maps and recompute summaries."""
from collections import deque,Counter
from pathlib import Path
import sys,datetime
from unified_metrics import read,table,save,digest,aggregate
from mapf import Grid,read_scenario,validate,metrics

labels={'dbcar':'DB-CAR','lacam':'LaCAM','pibt':'LaCAM* PIBT','pibt_swap':'LaCAM* Swap'}
cache={}
def distances(width,free,start,goal):
    queue=deque([start]);dist={start:0}
    while goal not in dist:
        u=queue.popleft()
        for v in (u-1,u+1,u-width,u+width):
            if v in free and v not in dist and abs(u%width-v%width)+abs(u//width-v//width)==1:
                queue.append(v);dist[v]=dist[u]+1
    return dist[goal]

def replay(paths,w,free,starts,goals):
    assert len(paths)==len(starts)==len(goals)
    arrivals=[]
    for path,a,b in zip(paths,starts,goals):
        assert path[0]==a and path[-1]==b and set(path)<=free
        arrivals.append(max([0]+[t+1 for t,v in enumerate(path) if v!=b]))
    for t in range(max(map(len,paths))):
        now=[p[min(t,len(p)-1)] for p in paths]
        assert len(set(now))==len(paths)
        if t:
            edges=set()
            for x,y in zip(prev,now):
                assert abs(x%w-y%w)+abs(x//w-y//w)<=1 and (y,x) not in edges
                edges.add((x,y))
        prev=now
    return max(arrivals),sum(arrivals)

def audit(folder):
    if not __debug__:raise RuntimeError('Run without -O')
    env=read(folder/'environment.json')
    for f,h in env['hashes'].items():assert digest(Path(f))==h,f
    cases=table(Path('results/dbcar_compare/instances.csv'))
    cfg=read(Path('configs/unified_50_100.json'))
    keys={(Path(m['map']).name,Path(s).name,n,z) for m in cfg['maps'] for s in m['scenarios'] for n in m['agents'] for z in cfg['seeds']}
    assert len(cases)==len(keys)==len(set(c['case_id'] for c in cases))==36
    assert len(list(folder.glob('??_*.json')))==144
    records=[];times=[];checks=[]
    for i,c in enumerate(cases):
        m,s=c['map'],c['scenario']
        n,z=int(c['agents']),int(c['seed'])
        assert int(c['seconds'])==5
        keys.remove((m,s,n,z))
        grid=Grid.read(Path('data')/m)
        a,b=read_scenario(Path('data')/s,grid,n,m)
        lines=(Path('data')/m).read_text().splitlines()[4:]
        w=len(lines[0])
        free={y*w+x for y,line in enumerate(lines) for x,v in enumerate(line) if v in '.GS'}
        tasks=(Path('data')/s).read_text().splitlines()[1:n+1]
        for x,y,line in zip(a,b,tasks):
            sx,sy,gx,gy=map(int,line.split()[4:8])
            assert (x,y)==(sx+sy*w,gx+gy*w)
            if (m,x,y) not in cache:cache[m,x,y]=distances(w,free,x,y)
        lb=max(cache[m,x,y] for x,y in zip(a,b))
        group=[]
        for alg,label in labels.items():
            p=folder/f'{i:02}_{alg}.json'
            d=read(p)
            assert d['case']==c and d['algorithm']==alg
            paths=d['paths'];first=d['first_s'];elapsed=d['runtime_s']
            times.append((d['finished'],i,alg))
            assert elapsed>0 and (first is None)==(not paths)
            u=soc=None
            if paths:
                assert d['validation']['valid'] and validate(grid,a,b,paths)['valid'],p
                u,soc=replay(paths,w,free,a,b)
                assert (u,soc)==metrics(paths) and u>=lb and 0<=first<=elapsed
            valid=bool(paths and first<=5)
            if alg=='dbcar':
                assert d['log']['lower_bound']==lb
            if alg.startswith('pibt'):
                found=[t for t,msg in d['log']['events'] if msg.startswith('initial solution found')]
                assert found==([first] if paths else [])
            group.append(dict(case_id=c['case_id'],map=m.split('-')[0].capitalize(),scene=int(s[-7:-5]),
                agents=n,seed=z,algorithm=label,valid=valid,status='solved' if valid else ('late' if paths else 'no_solution'),
                makespan=u if valid else None,soc=soc if valid else None,lb=lb,
                gap_pct=100*(u-lb)/lb if valid else None,first_s=first if valid else None,runtime_s=elapsed,
                file=p.name,sha256=digest(p)))
        for r in group:r.update(common3=all(x['valid'] for x in group[:3]),common4=all(x['valid'] for x in group))
        records.extend(group)
    assert not keys
    order=env['order']
    assert [(i,alg) for t,i,alg in sorted(times)]==[(i,k) for i in range(36) for k in order[i%4:]+order[:i%4]]
    save(folder/'metrics.csv',records)
    save(folder/'summary.csv',aggregate(records))
    for cols,file in [(('map','agents'),'by_scale'),(('map','scene','agents'),'by_scene')]:
        groups=[]
        for key in sorted({tuple(r[c] for c in cols) for r in records}):
            groups.extend({**dict(zip(cols,key)),**x} for x in aggregate([r for r in records if tuple(r[c] for c in cols)==key]))
        save(folder/(file+'.csv'),groups)
    print('Valid',Counter(x['algorithm'] for x in records if x['valid']))
    print('Statuses',Counter(x['status'] for x in records))
    print('Max runtime',max(x['runtime_s'] for x in records))
if __name__=='__main__':
    audit(Path(sys.argv[1] if len(sys.argv)>1 else 'results/fair_local'))
