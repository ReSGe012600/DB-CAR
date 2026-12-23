"""Aggregate all failures as well as valid solutions. No fabricated scores."""
import argparse
import csv
from collections import defaultdict
from pathlib import Path
import statistics


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    groups = defaultdict(list)
    with (args.directory / "results.csv").open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            groups[row["map"], row["agents"], row["variant"]].append(row)
    fields = ["map", "agents", "variant", "runs", "valid_solutions", "timeouts", "invalid",
              "success_rate", "makespan_mean", "makespan_std", "solve_seconds_mean"]
    with (args.directory / "summary.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for (name, agents, variant), rows in sorted(groups.items()):
            successful = [r for r in rows if r["valid"] == "True"]
            values = [float(r["makespan"]) for r in successful]
            writer.writerow(dict(map=name, agents=agents, variant=variant, runs=len(rows),
                                 valid_solutions=len(values), timeouts=sum(r["status"] == "timeout" for r in rows),
                                 invalid=sum(r["status"] == "invalid" for r in rows),
                                 success_rate=len(values)/len(rows),
                                 makespan_mean=statistics.mean(values) if values else None,
                                 makespan_std=statistics.stdev(values) if len(values)>1 else None,
                                 solve_seconds_mean=statistics.mean(float(r["solve_seconds"]) for r in rows)))


if __name__ == "__main__":
    main()
