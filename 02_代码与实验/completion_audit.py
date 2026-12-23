"""Technical completion audit; never reruns or alters frozen experiment results."""
from collections import Counter, deque
import hashlib
import csv
import json
from pathlib import Path
import time

from mapf import Grid, metrics, read_scenario, validate


def check_pairing(root):
    def rows(name):
        with (root/name).open(encoding="utf-8-sig",newline="") as f:
            return list(csv.DictReader(f))
    cases=rows("evaluation_protocol/instances.csv")
    merged=rows("evaluation_protocol/main_results_for_merge.csv")
    raw=rows("results/main_evaluation/results.csv")
    ids={r["case_id"]:r for r in cases}
    assert len(ids)==len(cases)==len(merged)==len(raw)==36
    assert set(ids)=={r["case_id"] for r in merged}
    assert len({r["paths_file"] for r in merged})==36
    for r in merged:
        case=ids[r["case_id"]]
        row=json.loads((root/r["paths_file"]).read_text())["summary"]
        values={k:"" if v is None else str(v) for k,v in row.items()}
        assert all(values[k]==case[k] for k in ("map","scenario","agents","seed"))
        assert float(case["seconds"])==5 and row["variant"]=="enhanced"
        assert all(values[k]==r[k] for k in ("status","valid","makespan","soc","solve_seconds","first_solution_seconds"))
        assert values in raw
        raw.remove(values)
    study=root/"results/enhanced_ablation_sensitivity"
    cfg=json.loads((root/"configs/enhanced_ablation_sensitivity.json").read_text())
    shared=set()
    failed=0
    for item in cfg["instances"]:
        for seed in cfg["seeds"]:
            prefix=f"{item['map']}_{item['scenario']}_{item['agents']}_{seed}"
            shared.add(prefix)
            blob=(study/(prefix+"_initial.json")).read_bytes()
            initial=json.loads(blob)
            failed+=initial is None
            for variant in cfg["variants"]:
                row=json.loads((study/(prefix+"_"+variant+".json")).read_text())["summary"]
                assert all(row[k]==v for k,v in item.items())
                assert row["seed"]==seed and row["variant"]==variant
                assert row["initial_sha256"]==hashlib.sha256(blob).hexdigest()
                assert (initial is None)==(row["status"]=="initial_timeout")
                if initial is not None:
                    assert metrics(initial)[0]==row["initial_makespan"]
    assert len(shared)==36 and len(set(cfg["variants"]))==7
    return dict(merge_matches=len(ids),shared_starts=len(shared),failed_starts=failed,
                variants_per_start=len(cfg["variants"]))


def main():
    if not __debug__:
        raise RuntimeError("Run without -O to enable audit assertions")
    root=Path(__file__).resolve().parent
    out=root/"audit"
    out.mkdir(exist_ok=True)
    provenance=json.loads((root/"data/provenance.json").read_text())
    assert len({item["file"] for item in provenance})==len(provenance)==78
    pairing=check_pairing(root)
    for item in provenance:
        assert hashlib.sha256((root/"data"/item["file"]).read_bytes()).hexdigest()==item["sha256"]
    manifest=json.loads((root/"evaluation_protocol/frozen_manifest.json").read_text())
    for name,digest in manifest["hashes"].items():
        assert hashlib.sha256((root/name).read_bytes()).hexdigest()==digest
    map_stats=[]
    for path in sorted((root/"data").glob("*.map")):
        grid=Grid.read(path)
        remaining=set(grid.free)
        components=0
        while remaining:
            components+=1
            queue=deque([remaining.pop()])
            while queue:
                for v in grid.neighbors(queue.popleft()):
                    if v in remaining:
                        remaining.remove(v);queue.append(v)
        scenes=sorted((root/"data").glob(path.stem+"-random-*.scen"))
        record_counts=[len([l for l in p.read_text().splitlines()[1:] if l.strip()]) for p in scenes]
        map_stats.append(dict(map=path.name,width=grid.width,height=grid.height,
            free=len(grid.free),blocked=grid.width*grid.height-len(grid.free),
            connected_components=components,scenario_files=len(scenes),
            records_min=min(record_counts),records_max=max(record_counts)))
    checks=[]
    distance_cache={}
    for folder,expected in [("main_evaluation",36),("enhanced_ablation_sensitivity",252)]:
        files=sorted((root/"results"/folder).glob("run_*.json")) if folder=="main_evaluation" else [
            p for p in (root/"results"/folder).glob("*.json") if "_initial" not in p.name and p.name not in ("config.json","sources.json","environment.json")]
        assert len(files)==expected,(folder,len(files))
        valid_count=0
        statuses=Counter()
        max_overrun=0
        for file in files:
            d=json.loads(file.read_text())
            row,result=d["summary"],d["result"]
            statuses[row["status"]]+=1
            if result is None or result["paths"] is None:
                assert not row["valid"] and row["makespan"] is None and row["soc"] is None
                continue
            name=row["map"] if row["map"].endswith(".map") else row["map"]+".map"
            scene=row["scenario"] if str(row["scenario"]).endswith(".scen") else name[:-4]+f"-random-{row['scenario']}.scen"
            grid=Grid.read(root/"data"/name)
            starts,goals=read_scenario(root/"data"/scene,grid,int(row["agents"]),name)
            assert validate(grid,starts,goals,result["paths"])["valid"],file
            assert metrics(result["paths"])==(row["makespan"],row["soc"]),file
            distances=[]
            for s,g in zip(starts,goals):
                if (name,g) not in distance_cache:
                    distance_cache[name,g]=grid.distances(g,time.perf_counter()+120)
                distances.append(distance_cache[name,g][s])
            lower=max(distances)
            assert result["lower_bound"]==lower and row["makespan"]>=lower,file
            history=result["history"]
            q=[tuple(x["quality"]) for x in history]
            if row["variant"]=="no_bottleneck":
                q=[(x[0],x[2]) for x in q]
            assert all(b<a for a,b in zip(q,q[1:])),file
            assert all(b["seconds"]>=a["seconds"] for a,b in zip(history,history[1:])),file
            if history:
                assert history[-1]["quality"][0]==row["makespan"],file
            max_overrun=max(max_overrun,result["solve_seconds"]-(5 if folder=="main_evaluation" else 2))
            valid_count+=1
        checks.append(dict(batch=folder,records=len(files),valid_paths=valid_count,
            statuses=dict(statuses),recomputed_metrics=True,recomputed_static_lower_bounds=True,
            monotone_accepted_quality=True,max_budget_overrun_seconds=max_overrun))
    summary=dict(data_files_sha256_verified=len(provenance),frozen_hashes_verified=len(manifest["hashes"]),
        maps=map_stats,batches=checks,pairing=pairing,external_baselines="excluded; not supplied",report_layout="excluded")
    (out/"technical_audit.json").write_text(json.dumps(summary,indent=2),encoding="utf-8")
    print(json.dumps(summary,ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
