"""Verify frozen held-out evaluation and export shareable report tables."""
from collections import defaultdict, Counter
import csv
import hashlib
import json
from pathlib import Path
import statistics

from mapf import Grid, read_scenario, validate


def main():
    root = Path("results/main_evaluation")
    protocol = Path("evaluation_protocol")
    manifest = json.loads((protocol/"frozen_manifest.json").read_text())
    for name,digest in manifest["hashes"].items():
        assert hashlib.sha256(Path(name).read_bytes()).hexdigest()==digest, name
    expected = list(csv.DictReader((protocol/"instances.csv").open(encoding="utf-8-sig")))
    mapping = {(r["map"],r["scenario"],int(r["agents"]),int(r["seed"])):r["case_id"] for r in expected}
    details = []
    for p in sorted(root.glob("run_*.json")):
        detail = json.loads(p.read_text())
        detail["source_file"] = str(p)
        details.append(detail)
    assert len(details)==len(mapping)==36
    groups, exports = defaultdict(list), []
    for d in details:
        r = d["summary"]
        key = r["map"],r["scenario"],r["agents"],r["seed"]
        assert key in mapping
        if d["result"]["paths"]:
            grid = Grid.read(Path("data")/r["map"])
            starts,goals = read_scenario(Path("data")/r["scenario"],grid,r["agents"])
            assert validate(grid,starts,goals,d["result"]["paths"])["valid"]
        groups[r["map"],r["scenario"],r["agents"]].append(d)
        exports.append(dict(case_id=mapping[key],algorithm="enhanced_deadline_replanning",
            status=r["status"],valid=r["valid"],makespan=r["makespan"],soc=r["soc"],
            first_solution_seconds=r["first_solution_seconds"],solve_seconds=r["solve_seconds"],
            paths_file=d["source_file"]))
    assert len({x["case_id"] for x in exports})==36
    with (protocol/"main_results_for_merge.csv").open("w",encoding="utf-8-sig",newline="") as handle:
        writer=csv.DictWriter(handle,fieldnames=list(exports[0]));writer.writeheader();writer.writerows(exports)
    summary=[]
    lines=["# 冻结场景上的主方法端到端评估", "",
        "三图、场景21/22、两种数量、三个种子，每次总预算5秒。源码、数据和配置哈希已复核。",
        "这些数据仅评价主方法，外部两个基线尚未提供，因此没有方法间优劣结论。", "",
        "| 地图 | 场景 | 数量 | 成功/总数 | makespan均值±样本标准差 | SOC均值 | 首解时间均值/秒 |",
        "|---|---|---|---|---|---|---|"]
    for (name,scene,n),batch in sorted(groups.items()):
        ok=[d for d in batch if d["summary"]["valid"]]
        values=[d["summary"]["makespan"] for d in ok]
        row=dict(map=name,scenario=scene,agents=n,runs=len(batch),valid=len(ok),
            makespan_mean=statistics.mean(values) if values else None,
            makespan_std=statistics.stdev(values) if len(values)>1 else None,
            initial_makespan_mean=statistics.mean(d["result"]["initial_quality"][0] for d in ok) if ok else None,
            soc_mean=statistics.mean(d["summary"]["soc"] for d in ok) if ok else None,
            first_seconds_mean=statistics.mean(d["summary"]["first_solution_seconds"] for d in ok) if ok else None,
            improved=sum(d["summary"]["makespan"]<d["result"]["initial_quality"][0] for d in ok),
            lower_bound_hits=sum(d["summary"]["makespan"]==d["result"]["lower_bound"] for d in ok))
        summary.append(row)
        value=f"{row['makespan_mean']:.2f}±{row['makespan_std']:.2f}" if len(values)>1 else str(row["makespan_mean"] or "—")
        soc = f"{row['soc_mean']:.2f}" if row["soc_mean"] is not None else "—"
        first = f"{row['first_seconds_mean']:.3f}" if row["first_seconds_mean"] is not None else "—"
        lines.append(f"| {name} | {scene} | {n} | {len(ok)}/{len(batch)} | {value} | {soc} | {first} |")
    with (root/"case_summary.csv").open("w",encoding="utf-8-sig",newline="") as handle:
        writer=csv.DictWriter(handle,fieldnames=list(summary[0]));writer.writeheader();writer.writerows(summary)
    counts=Counter(d["summary"]["status"] for d in details)
    lines += ["",f"全部状态计数为{dict(counts)}。",
        f"成功后进一步降低初始makespan的运行数为{sum(x['improved'] for x in summary)}。",
        f"最终达到静态距离下界的运行数为{sum(x['lower_bound_hits'] for x in summary)}。",
        "初始解已达下界时提前停止，不能据此认为SOC也全局最优。",
        "失败makespan和SOC留空，成功均值不包含失败；成功率分母始终保留三种子。",
        "不同场景和数量具有相关性，均值标准差是描述统计，没有显著性检验。",
        "本批结果出齐后不据此修改冻结代码，后续修改需另设独立测试集。",
        "基线合并使用evaluation_protocol中的实例清单与模板，尚未收到的结果不填入主表。"]
    (root/"MAIN_EVALUATION_REPORT.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    print("Verified",len(details),dict(counts))


if __name__ == "__main__":
    main()
