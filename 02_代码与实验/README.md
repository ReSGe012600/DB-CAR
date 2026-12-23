# DB-CAR 代码与实验复现

请在本目录运行命令。实测 Windows 11、Intel Core Ultra 7 265K、Python 3.14.10。路径清单按 Windows 格式保存。核验时不要启用 -O。只复核现有结果无需重新求解。

## 先找结果

| 位置 | 内容 |
|---|---|
| [正式同机结果](results/fair_local/report.md) | DB-CAR、LaCAM 与两种 LaCAM* 配置各 36 次。三图、场景 21/22、50/100 台、种子 0/1/2、5 秒上限。metrics.csv 为逐次数据，summary.csv 为汇总，process.csv 为搜索过程 |
| [高密度扩展](results/main_evaluation/MAIN_EVALUATION_REPORT.md) | 36 次独立主方法实验。旧目录名 main_evaluation 沿用冻结清单，不能作为正式三方对照 |
| [消融与敏感性](results/enhanced_ablation_sensitivity/INTERPRETATION.md) | 场景 13/14，36 份共享初解 × 7 种配置 |
| [补充分析](../01_写作与汇报/05_扩展实验与消融.md) | budget 保存 60 次预算实验，critical 保存 16 次关键者消融，supplement 放两批汇总和图表 |

results/dbcar_compare 仅保存冻结的正式任务清单，evaluation_protocol 保存高密度扩展核验材料。两个目录的文件名被代码和哈希清单引用。不要移动或改名。data 内含三图和 75 个场景，provenance.json 记录下载来源与哈希。仅在需重新获取数据时在副本执行 python download_data.py。

## 复核与画图

~~~powershell
python -m unittest discover -s tests
python fair_check.py
python completion_audit.py
python supplement.py
~~~

以上会重建统计文件。求解器和绘图库依赖已在本机单独保存，新环境执行以下两条安装命令。本机若已有依赖可直接运行绘图命令。

~~~powershell
python -m pip install --target .baseline_deps -r requirements-fair.txt
python -m pip install --target .plotdeps -r requirements-plot.txt
python fair_report.py
python plot_main_evaluation.py
python plot_study.py results/enhanced_ablation_sensitivity
python plot_supplement.py
~~~

## 重新求解

使用尚不存在的输出目录，正式实验串行约 7 分钟，高密度扩展预算约 3 分钟，共享初解消融预算约 11 分 24 秒，预算诊断约 2 分钟，配对约 32 秒。墙钟调度会带来差异。

~~~powershell
python fair_run.py results/fair_repeat
python fair_check.py results/fair_repeat
python fair_report.py results/fair_repeat
python run_experiments.py --config configs/main_evaluation.json --output results/new_main
python summarize.py results/new_main
python evaluate_optimizer.py --config configs/enhanced_ablation_sensitivity.json --output results/new_study
python study_report.py results/new_study
python additional_runs.py budget results/new_budget --workers 4
python additional_runs.py critical results/new_critical
~~~

## 实现位置

- mapf.py 读取数据、计算指标、验证路径。initial_solution.py 构造初解，deadline_method.py 负责主循环，optimized_repair.py 评分和协同修复。增强配置为 configs/unified_50_100.json。
- fair_run.py 同机轮换调用，fair_check.py 独立回放，unified_metrics.py 提供公共统计函数。原跨机合并命令不再使用。fair_report.py 生成正式同机图表。原始路径保存在 JSON，运行顺序和源码哈希见 environment.json。
- baseline_src 内提供组员的 LaCAM 与 pycam 模块，保留来源、上游元数据和许可证。基线由 fair_run.py 调用。
- main_evaluation_report.py、completion_audit.py 和 supplement.py 针对原扩展批次。原始代码、配置及数据的哈希保持不变。AI 用于讨论方案、辅助实现、整理与复核，提交前各成员需核验自己的工作。
