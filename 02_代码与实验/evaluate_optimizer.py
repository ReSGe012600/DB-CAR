"""Identical-start optimizer experiments. Construction budget is reported separately."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import time

from mapf import Grid, read_scenario, validate, metrics, BudgetExpired
from initial_solution import construct_initial
from deadline_method import solve

OPTIONS = {"original": {}, "enhanced": {"enhanced": True},
           "fast_repair_only": {"enhanced": True, "enhanced_guidance": False},
           "enhanced_fixed": {"enhanced": True, "adaptive": False},
           "enhanced_spatial": {"enhanced": True, "prediction": False}}
OPTIONS.update(no_cache={"enhanced": True, "cache_enabled": False},
               no_bottleneck={"enhanced": True, "bottleneck": False},
               fixed_k4={"enhanced": True, "adaptive": False, "fixed_size": 4},
               fixed_k8={"enhanced": True, "adaptive": False, "fixed_size": 8},
               fixed_k16={"enhanced": True, "adaptive": False, "fixed_size": 16})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    config = json.loads(args.config.read_text())
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output/"config.json").write_text(json.dumps(config,indent=2),encoding="utf-8")
    sources = {str(p):hashlib.sha256(p.read_bytes()).hexdigest()
               for p in map(Path,["mapf.py","initial_solution.py","deadline_method.py","optimized_repair.py","evaluate_optimizer.py"])}
    (args.output/"sources.json").write_text(json.dumps(sources,indent=2),encoding="utf-8")
    rows = []
    with (args.output/"results.csv").open("w",encoding="utf-8-sig",newline="") as f:
        writer = None
        for item in config["instances"]:
            grid = Grid.read(Path("data")/(item["map"]+".map"))
            for seed in config["seeds"]:
                name = item["map"]+"_"+str(item["scenario"])+"_"+str(item["agents"])+"_"+str(seed)
                starts, goals = read_scenario(Path("data")/(item["map"]+f"-random-{item['scenario']}.scen"),grid,item["agents"])
                initial = None
                begin = time.perf_counter()
                if "frozen_directory" in config:
                    old = json.loads((Path(config["frozen_directory"])/f"initial_{seed}.json").read_text())
                    assert old["starts"]==starts and old["goals"]==goals
                    initial = old["paths"]
                elif "initial_directory" in config:
                    initial = json.loads((Path(config["initial_directory"])/(name+"_initial.json")).read_text())
                else:
                    end = begin+config["construction_seconds"]
                    try:
                        distances = [grid.distances(g,end) for g in goals]
                        lb = max(distances[i][starts[i]] for i in range(len(starts)))
                        initial = construct_initial(grid,starts,goals,distances,
                            max(lb+16,int(1.5*lb+0.999)),end,seed,{})
                    except BudgetExpired:
                        pass
                initial_blob = json.dumps(initial)
                (args.output/(name+"_initial.json")).write_text(initial_blob,encoding="utf-8")
                initial_sha = hashlib.sha256(initial_blob.encode()).hexdigest()
                construction_seconds = time.perf_counter()-begin
                if "initial_directory" in config:
                    construction_seconds = json.loads((Path(config["initial_directory"])/"construction.json").read_text())[name]["seconds"]
                if initial is not None:
                    assert validate(grid,starts,goals,initial)["valid"]
                # Rotate evaluation order by seed to reduce systematic ordering effects.
                variants = list(config["variants"])
                offset = seed % len(variants)
                variants = variants[offset:]+variants[:offset]
                for variant in variants:
                    result = solve(grid,starts,goals,seconds=config["optimization_seconds"],
                        seed=seed,initial_paths=initial,**OPTIONS[variant]) if initial is not None else None
                    valid = bool(result and result["paths"] and validate(grid,starts,goals,result["paths"])["valid"])
                    if result and result["paths"]:
                        assert valid
                    cost,soc = metrics(result["paths"]) if valid else (None,None)
                    row = dict(map=item["map"],scenario=item["scenario"],agents=item["agents"],seed=seed,
                        variant=variant,valid=valid,status=result["status"] if result else "initial_timeout",
                        initial_makespan=metrics(initial)[0] if initial else None,makespan=cost,soc=soc,
                        construction_seconds=construction_seconds,solve_seconds=result["solve_seconds"] if result else None,
                        accepted=result["accepted"] if result else 0,initial_sha256=initial_sha)
                    (args.output/(name+"_"+variant+".json")).write_text(json.dumps(dict(summary=row,result=result)),encoding="utf-8")
                    rows.append(row)
                    if writer is None:
                        writer = csv.DictWriter(f,fieldnames=list(row))
                        writer.writeheader()
                    writer.writerow(row)
                    f.flush()
                    print(name,variant,row["status"],row["initial_makespan"],cost,flush=True)


if __name__ == "__main__":
    main()
