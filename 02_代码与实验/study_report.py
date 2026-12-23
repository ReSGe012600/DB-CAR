"""Enhanced ablation/sensitivity report, all outcomes and effective sizes retained."""
import argparse
from collections import defaultdict, Counter
import csv
import json
from pathlib import Path
import statistics

from mapf import Grid, read_scenario, validate

ORDER = ["enhanced", "no_cache", "no_bottleneck", "enhanced_spatial", "fixed_k4", "fixed_k8", "fixed_k16"]


def avg(values):
    return statistics.mean(values) if values else None


def write_csv(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("directory",type=Path)
    args = parser.parse_args()
    root = args.directory
    config = json.loads((root/"config.json").read_text())
    expected = len(config["instances"])*len(config["seeds"])*len(config["variants"])
    rows = list(csv.DictReader((root/"results.csv").open(encoding="utf-8-sig")))
    assert len(rows)==expected, "Experiment incomplete"
    groups, pairs, records = defaultdict(list), defaultdict(dict), []
    for row in rows:
        key = row["map"],row["scenario"],row["agents"],row["seed"]
        filename = "_".join(key)+"_"+row["variant"]+".json"
        detail = json.loads((root/filename).read_text())
        result = detail["result"]
        pair = pairs[key]
        pair[row["variant"]] = row
        active = bool(result and result["initial_quality"][0] > result["lower_bound"])
        events = result["iterations"] if result else []
        if row["valid"]=="True":
            grid = Grid.read(Path("data")/(row["map"]+".map"))
            starts,goals = read_scenario(Path("data")/(row["map"]+f"-random-{row['scenario']}.scen"),grid,int(row["agents"]))
            assert validate(grid,starts,goals,result["paths"])["valid"]
            assert all(set(e["critical"]) <= set(e["subset"]) for e in events if "subset" in e)
        row.update(active=active,
                   ratio=float(row["makespan"])/float(row["initial_makespan"]) if row["makespan"] and float(row["initial_makespan"]) else None,
                   iterations=len(events),
                   mean_actual_k=avg([e["actual_size"] for e in events if "actual_size" in e]),
                   mean_requested_k=avg([e["requested_size"] for e in events]),
                   critical_size_override_fraction=avg([float(e["actual_size"]>e["requested_size"]) for e in events if "actual_size" in e]),
                   prediction_seconds=sum(e.get("prediction_seconds",0) for e in events),
                   cache_hits=sum(e.get("prediction",{}).get("cache")=="hit" for e in events),
                   recomputed=sum(e.get("prediction",{}).get("cache")=="recomputed" for e in events))
        records.append(row)
        groups[row["map"],row["scenario"],row["agents"],row["variant"]].append(row)
    for pair in pairs.values():
        assert len(pair)==len(config["variants"])
        assert len({r["initial_sha256"] for r in pair.values()})==1
    write_csv(root/"diagnostics.csv",records)
    summary = []
    for (name,scene,n,variant), batch in sorted(groups.items()):
        ok=[r for r in batch if r["valid"]=="True"]
        costs=[float(r["makespan"]) for r in ok]
        summary.append(dict(map=name,scenario=scene,agents=n,variant=variant,runs=len(batch),
            valid=len(ok),active_runs=sum(r["active"] for r in batch),
            makespan_mean=avg(costs),makespan_std=statistics.stdev(costs) if len(costs)>1 else None,
            soc_mean=avg([float(r["soc"]) for r in ok]),
            normalized_makespan_mean=avg([r["ratio"] for r in ok if r["ratio"] is not None]),
            solve_seconds_mean=avg([float(r["solve_seconds"]) for r in ok]),
            actual_k_mean=avg([r["mean_actual_k"] for r in ok if r["mean_actual_k"] is not None])))
    write_csv(root/"summary.csv",summary)
    aggregates=[]
    for variant in ORDER:
        batch=[r for r in records if r["variant"]==variant]
        ok=[r for r in batch if r["valid"]=="True"]
        active=[r for r in ok if r["active"]]
        aggregates.append(dict(variant=variant,runs=len(batch),valid=len(ok),active=len(active),
            ratio_all=avg([r["ratio"] for r in ok if r["ratio"] is not None]),
            ratio_active=avg([r["ratio"] for r in active if r["ratio"] is not None]),
            active_actual_k=avg([r["mean_actual_k"] for r in active if r["mean_actual_k"] is not None]),
            active_iterations_mean=avg([r["iterations"] for r in active]),
            active_prediction_seconds_mean=avg([r["prediction_seconds"] for r in active])))
    write_csv(root/"aggregate.csv",aggregates)
    comparisons=[]
    for other in ORDER[1:]:
        counts=Counter()
        active_counts=Counter()
        for pair in pairs.values():
            a,b=pair["enhanced"],pair[other]
            if a["valid"]!="True" or b["valid"]!="True":
                counts["excluded_failure"]+=1
                continue
            x,y=float(a["makespan"]),float(b["makespan"])
            verdict="win" if x<y else "loss" if x>y else "tie"
            counts[verdict]+=1
            if a["active"]:
                active_counts[verdict]+=1
        comparisons.append(dict(against=other,win=counts["win"],tie=counts["tie"],loss=counts["loss"],
            excluded_failure=counts["excluded_failure"],active_win=active_counts["win"],
            active_tie=active_counts["tie"],active_loss=active_counts["loss"]))
    write_csv(root/"paired_comparison.csv",comparisons)
    lines=["# 增强版消融与邻域规模敏感性实验", "",
        f"预先配置{len(config['instances'])}组地图/场景/规模，{len(config['seeds'])}个种子，7个配置，共{expected}次运行。",
        "每组先用最多5秒构造共享初始路径，随后每个版本获得2秒独立优化预算。",
        "优化预算包含距离预处理和提供路径验证；构造时间单独报告，不能称为2秒端到端实验。",
        "各版本初始路径SHA256一致。失败保留，不在失败实例上虚构质量指标。",
        "按种子轮换配置执行顺序，减少固定顺序造成的系统性偏差。", "",
        "## 配置", "",
        "enhanced为完整增强版；no_cache仅关闭缓存；no_bottleneck关闭瓶颈数量接受；",
        "enhanced_spatial采用空间交集选人；fixed_k4/8/16固定期望邻域规模。",
        "关闭缓存时复用同一参考轨迹随机状态重新计算，避免额外随机抽样混入缓存消融。",
        "固定规模仍至少包含全部关键智能体，因此实际规模可能大于k，diagnostics.csv记录实际值。", "",
        "## 汇总", "",
        "| 配置 | 合法解/总数 | 有优化空间运行数 | 全部成功运行的最终/初始makespan | 有优化空间的最终/初始makespan |",
        "|---|---|---|---|---|"]
    for r in aggregates:
        def fmt(v):
            return f"{v:.4f}" if v is not None else "—"
        lines.append(f"| {r['variant']} | {r['valid']}/{r['runs']} | {r['active']} | {fmt(r['ratio_all'])} | {fmt(r['ratio_active'])} |")
    lines += ["", "比值越低表示相对同一起始解改善越大。跨场景先在每个运行内归一化，再汇总。",
              "有优化空间指初始makespan大于静态距离下界，是运行前可计算的条件。",
              "该子集单独披露，不能替代全部实例成功率或偷偷删除平局。", "",
              "## 完整方法的配对胜平负", "",
              "| 对照 | 胜 | 平 | 负 | 未共同成功 | 有空间子集胜/平/负 |",
              "|---|---|---|---|---|---|"]
    for r in comparisons:
        lines.append(f"| {r['against']} | {r['win']} | {r['tie']} | {r['loss']} | {r['excluded_failure']} | {r['active_win']}/{r['active_tie']}/{r['active_loss']} |")
    lines += ["", "## 统计与结论边界", "",
        "summary.csv按地图、场景、数量列出三种子的均值、样本标准差、SOC、耗时和实际邻域规模。",
        "aggregate.csv的总体比值是描述统计，同一场景不同种子和数量相关，不能视作独立地图样本。",
        "没有进行显著性检验，也不根据本轮结果再调参后重用本批作为最终测试集。",
        "初始解达到下界时各版本提前结束，不应据此声称某组件没有作用。",
        "固定起始路径诊断用于解释核心机制，不能代替全组相同总预算下的外部基线对照。",
        "不要求完整方法在所有配置上获胜，所有反例与失败都保留。",
        "缓存命中、重算次数、各轮质量键和完整路径均可由JSON回溯。"]
    (root/"STUDY_REPORT.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    print("Verified",expected,"runs; valid",sum(r["valid"] for r in aggregates),
          "active",sum(r["active"] for r in aggregates))


if __name__ == "__main__":
    main()
