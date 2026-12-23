# DB-CAR · 多智能体路径规划

在仓库里，即使大部分机器人已经到达目标，最后一台机器人的到达时间仍决定整批任务何时完成。DB-CAR 以最小化这个时间（Makespan）为目标，在避免同一时刻占用同一位置或迎面交换位置的约束下，为多台机器人规划路径。

[方法与推导](01_写作与汇报/03_DB-CAR方法与推导.md) · [实验结果](02_代码与实验/results/fair_local/report.md) · [复现指南](02_代码与实验/README.md) · [扩展与消融](01_写作与汇报/05_扩展实验与消融.md)

## 如何缩短完工时间

1. [构造初解](02_代码与实验/initial_solution.py)。先找到一组无冲突路径，计算各机器人单独行走时的最短路径长度。取其中的最大值，作为整批任务的工期下界。
2. [识别关键机器人](02_代码与实验/deadline_method.py)。要让整批任务提前完成，所有最晚到达的机器人都必须提前到达。算法从这些机器人出发，寻找可能阻挡它们的其他机器人。
3. [协同重规划](02_代码与实验/optimized_repair.py)。根据阻挡发生的时间和位置选择一组机器人，固定其余路径，尝试在更短的截止时间内重新规划。工期达到下界时即可停止。

## 同机实验

在 Moving AI 的 Random、Room、Warehouse 三张地图上，各取两个场景和两种规模（50、100 台），共 12 组任务。每组使用 3 个随机种子，每种方法共运行 36 次，单次预算 5 秒。

| 方法 | 找到合法解 | 工期达到下界 | 平均工期（步） |
| --- | ---: | ---: | ---: |
| **DB-CAR** | **36/36** | **36/36** | **65.14** |
| LaCAM | 34/36 | 7/36 | 69.00 |
| LaCAM\* PIBT | 27/36 | 6/36 | 109.27 |
| LaCAM\* Swap | 24/36 | 0/36 | 472.54 |

平均工期越短越好。为比较同一批任务，最后一列只统计四种方法都成功的 **22 次**。前两列统计全部 36 次。可查阅[逐次记录](02_代码与实验/results/fair_local/metrics.csv)和[汇总表](02_代码与实验/results/fair_local/summary.csv)。

![四种方法的同机实验对比](02_代码与实验/results/fair_local/comparison.png)

**适用范围**　在独立的[高密度扩展实验](02_代码与实验/results/main_evaluation/MAIN_EVALUATION_REPORT.md)中，DB-CAR 在 36 次运行中找到 32 个合法解，其中 22 个达到下界。高密度随机地图上的初解构造仍是主要瓶颈。

## 快速复核

仓库已包含地图、场景和路径记录。使用 Windows 和 Python，在仓库根目录打开 PowerShell，执行以下命令即可检查已有结果，无需重新求解。

```powershell
cd "02_代码与实验"
python -m unittest discover -s tests
python fair_check.py
python completion_audit.py
```

核验脚本会重建部分统计文件。请保留 Python 的断言检查，避免使用 `-O`。如需重新运行求解器或绘图，请参阅[依赖安装与完整命令](02_代码与实验/README.md)。

## 数据与基线

- 地图与场景来自 [Moving AI MAPF Benchmarks](https://movingai.com/benchmarks/mapf/)，[数据清单](02_代码与实验/data/provenance.json)记录了下载地址和 SHA-256 校验值。
- LaCAM 与 LaCAM\* 的实现见 [baseline_src](02_代码与实验/baseline_src)。其中 pycam 源自 [Kei18/py-lacam](https://github.com/Kei18/py-lacam)，保留[上游 MIT 许可证](02_代码与实验/baseline_src/upstream_LICENCE.txt)。
