"""Shared table and aggregate functions for the same-machine benchmark."""
import csv,json,hashlib,statistics as st
from pathlib import Path


root=Path(__file__).resolve().parent
data=root/'results/unified'
def read(p):
    return json.loads(p.read_text(encoding='utf-8-sig'))
def table(p):
    with p.open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))
def save(p,rows):
    with p.open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def aggregate(rows):
    out=[]
    for alg in dict.fromkeys(r['algorithm'] for r in rows):
        group=[r for r in rows if r['algorithm']==alg]
        good=[r for r in group if r['valid']]
        common=[r for r in group if r['common4']]
        triple=[r for r in group if r['common3'] and r['valid']] if alg!='LaCAM* Swap' else []
        x=dict(algorithm=alg,success=len(good),runs=len(group),rate_pct=round(100*len(good)/len(group),4),
               hits=sum(r['makespan']==r['lb'] for r in good))
        for subset,key,fields in [(group,'all',['runtime_s']),(good,'success',['first_s','makespan','soc','gap_pct']),
                                   (triple,'common3',['makespan','soc','gap_pct','first_s']),
                                   (common,'common4',['makespan','soc','gap_pct','first_s'])]:
            x[key+'_n']=len(subset) if not (key=='common3' and alg=='LaCAM* Swap') else None
            for field in fields:
                v=[r[field] for r in subset]
                x[key+'_'+field]=round(st.mean(v),5) if v else None
                x[key+'_'+field+'_sd']=round(st.stdev(v),5) if len(v)>1 else None
        out.append(x)
    return out