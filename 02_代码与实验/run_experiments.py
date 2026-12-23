"""Configuration-driven runner. All paths are relative to project root."""
import argparse
import csv
import hashlib
import json
import platform
from pathlib import Path
import time
import deadline_method

from mapf import Grid, read_scenario, solve, validate, metrics

ROOT = Path(__file__).resolve().parent
VARIANTS = {"full": {}, "no_prices": {"pricing": False},
            "random_neighborhood": {"critical": False}, "no_lns": {"lns": False}}
LATEST_VARIANTS = {"full": {}, "spatial_only": {"prediction": False},
                   "fixed_size": {"adaptive": False}, "no_bottleneck": {"bottleneck": False},
                   "legacy_initializer": {"initializer": "legacy"}}
LATEST_VARIANTS.update(enhanced={"enhanced": True},
                       no_cache={"enhanced": True, "cache_enabled": False},
                       enhanced_no_bottleneck={"enhanced": True, "bottleneck": False},
                       fast_repair_only={"enhanced": True, "enhanced_guidance": False},
                       enhanced_spatial={"enhanced": True, "prediction": False},
                       enhanced_fixed={"enhanced": True, "adaptive": False})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="configs/smoke.json")
    parser.add_argument("--output", required=True, help="New output directory, no overwrites")
    args = parser.parse_args()
    config = json.loads((ROOT / args.config).read_text(encoding="utf-8"))
    latest = config.get("algorithm") == "deadline_critical"
    solver_fn = deadline_method.solve if latest else solve
    variants = LATEST_VARIANTS if latest else VARIANTS
    output = ROOT / args.output
    output.mkdir(parents=True, exist_ok=False)
    (output / "config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
    metadata = {"python": platform.python_version(), "platform": platform.platform(),
                "processor": platform.processor(), "threads": 1,
                "sources": {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                            for p in (ROOT / "mapf.py", ROOT / "run_experiments.py", ROOT / "deadline_method.py", ROOT / "initial_solution.py", ROOT / "optimized_repair.py")}}
    (output / "environment.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    fields = ["map", "scenario", "agents", "seed", "variant", "status", "valid",
              "makespan", "soc", "lower_bound", "lb_relative_gap", "first_solution_seconds",
              "preprocess_seconds", "solve_seconds", "validation_seconds", "total_seconds",
              "attempts", "accepted"]
    with (output / "results.csv").open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        run_id = 0
        for item in config["maps"]:
            for scenario in item["scenarios"]:
                for count in item["agents"]:
                    for seed in config["seeds"]:
                        for variant in config["variants"]:
                            begin = time.perf_counter()
                            grid = Grid.read(ROOT / item["map"])
                            starts, goals = read_scenario(ROOT / scenario, grid, count,
                                                         Path(item["map"]).name)
                            options = dict(config.get("solver", {}))
                            options.update(variants[variant])
                            result = solver_fn(grid, starts, goals, seconds=config["seconds"],
                                           seed=seed, **options)
                            validation_begin = time.perf_counter()
                            check = validate(grid, starts, goals, result["paths"]) if result["paths"] else {"valid": False, "reason": "no_solution"}
                            validation_seconds = time.perf_counter()-validation_begin
                            cost, soc = metrics(result["paths"]) if check["valid"] else (None, None)
                            lb = result["lower_bound"]
                            row = {key: result.get(key) for key in fields}
                            row.update({"map": Path(item["map"]).name, "scenario": Path(scenario).name,
                                        "agents": count, "seed": seed, "variant": variant,
                                        "valid": check["valid"], "makespan": cost, "soc": soc,
                                        "lb_relative_gap": (cost-lb)/lb if cost is not None and lb else None,
                                        "validation_seconds": validation_seconds,
                                        "total_seconds": time.perf_counter()-begin})
                            if result["paths"] and not check["valid"]:
                                row["status"] = "invalid"
                            detail = {"result": result, "validation": check, "summary": row,
                                      "input_sha256": {str(p): hashlib.sha256((ROOT/p).read_bytes()).hexdigest()
                                                       for p in (item["map"], scenario)}}
                            (output / f"run_{run_id:04d}.json").write_text(json.dumps(detail), encoding="utf-8")
                            writer.writerow(row)
                            handle.flush()
                            print(run_id, row["map"], count, seed, variant, row["status"], cost, flush=True)
                            run_id += 1


if __name__ == "__main__":
    main()
