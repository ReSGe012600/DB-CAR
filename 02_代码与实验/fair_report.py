"""Rebuild same-machine report and chart from independently verified records."""
from pathlib import Path
import sys
from collections import Counter
from unified_metrics import read,table
sys.path[:0]=['.plotdeps','.baseline_deps']
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
plt.rcParams['font.sans-serif']=['Microsoft YaHei','SimHei','Noto Sans CJK SC','DejaVu Sans']
d=Path(sys.argv[1] if len(sys.argv)>1 else 'results/fair_local')
summ=table(d/'summary.csv')
raw=table(d/'metrics.csv')
n=summ[0]['common3_n']
n4=summ[0]['common4_n']
def pm(r,k,dec=2):
    return f"{float(r[k]):.{dec}f} ± {float(r[k+'_sd']):.{dec}f}" if r[k] else '—'
def result_table(rows,prefix):
    lines=['|方法|成功数与成功率|工期（步）|SOC（机器人·步）|首解（秒）|总耗时（秒）|下界差距|',
           '|---|---:|---:|---:|---:|---:|---:|']
    for x in rows:
        vals=[x['algorithm'],f"{x['success']}/36（{float(x['rate_pct']):.2f}%）",pm(x,prefix+'makespan'),pm(x,prefix+'soc'),
              pm(x,prefix+'first_s',3),pm(x,'all_runtime_s',3),f"{float(x[prefix+'gap_pct']):.2f}%"]
        lines.append('| '+' | '.join(vals)+' |')
    return '\n'.join(lines)
fig,axs=plt.subplots(2,2,figsize=(11,6.8),layout='constrained')
for ax,(title,key) in zip(axs.flat,[('成功率（全部 36 次）','rate_pct'),(f'最大完工时间（步，共同 {n} 次）','common3_makespan'),(f'总到达时间（机器人·步，共同 {n} 次）','common3_soc'),('首解与总耗时（秒，对数轴）','all_runtime_s')]):
    vals=[float(x[key]) for x in summ[:3]]
    ax.set_title(title,loc='left',fontsize=12)
    ax.set_yticks(range(3),[x['algorithm'] for x in summ[:3]])
    if key=='all_runtime_s':
        ax.set_xscale('log')
        for i,x in enumerate(summ[:3]):
            a=float(x['common3_first_s']);b=vals[i]
            ax.plot([a,b],[i,i],color='#bdc7cd',zorder=0)
            for t,col,l,dy in [(a,'#008377',f'首解（{n} 次）',8),(b,'#b45e1e','总耗时（36 次）',-15)]:
                ax.scatter(t,i,color=col,label=l if i==0 else None)
                ax.annotate(f'{t:.3f}',(t,i),xytext=(0,dy),textcoords='offset points',ha='center',fontsize=9)
        ax.set_xlim(.01,10);ax.set_ylim(-.6,2.6)
        ax.legend(loc='upper right',frameon=False,fontsize=8,ncol=1)
    else:
        bars=ax.barh(range(3),vals,color=['#007d72','#466792','#88759f'],height=.46)
        ax.bar_label(bars,labels=[f'{v:.2f}'+('%' if key=='rate_pct' else '') for v in vals],padding=4)
        ax.set_xlim(0,max(vals)*1.28)
    ax.invert_yaxis()
    ax.spines[['top','right','left']].set_visible(False)
    ax.tick_params(length=0)
fig.supxlabel('同机串行，单次 5 秒上限。质量与首解时间按三方共同成功实例统计，实际总耗时包含超时。',fontsize=10)
for ext in ['pdf','png']:fig.savefig(d/('comparison.'+ext),dpi=180,bbox_inches='tight')
env=read(d/'environment.json')
subset=Counter((r['map'],r['agents']) for r in raw if r['algorithm']=='DB-CAR' and r['common3']=='True')
init=sum(read(d/r['file'])['log']['initial_quality'][0]==int(r['lb']) for r in raw if r['algorithm']=='DB-CAR' and r['valid']=='True')
coverage='，'.join(f"{m} {subset[m,'50']}/{subset[m,'100']}" for m in ['Random','Room','Warehouse'])
scale=table(d/'by_scale.csv')
scale_lines=[]
for i in range(0,len(scale),4):
    group=scale[i:i+4]
    scale_lines.append('| '+' | '.join([group[0]['map'],group[0]['agents']]+[x['success']+'/6' for x in group]+[group[0]['common3_n']])+' |')
out=f"""# DB-CAR、LaCAM 与 LaCAM* 同机对照

本组正式对照取本轮同机结果。原来分机器运行的统计仅作历史复核。运行开始于 {env['start']}，结束于 {(d/'finished.txt').read_text()}。

## 实验设置

同一台 Intel Core Ultra 7 265K、Windows 11、Python {env['python']}、NumPy {env['numpy']}。同一个进程依次运行四种配置，限制常用数值库为单线程。每个实例轮换方法先后顺序，四种配置各有 9 次排在第一位。使用 Random、Room、Warehouse 地图的场景 21、22，每个场景取前 50 或 100 条任务，种子 0、1、2。每种方法 12 组任务各重复 3 次，共 36 次。

DB-CAR 使用增强配置。LaCAM 采用组员一的首解版本。组员二的 LaCAM* 使用 PIBT 配置生成器，另保留其简化 Swap 启发式变体。保留各方法的内部目标、随机数实现和停止条件。DB-CAR 工期到达下界可提前结束，LaCAM 首解即停，LaCAM* 继续改善内部累计代价。不能把用满预算解释为寻找首解用了 5 秒。

## 三种方法的主结果

每种方法成功率、总耗时按 36 次统计，其余列按三方共同成功的 {n} 次统计。数值为均值 ± 样本标准差，差距按每次 100×(U−LB)/LB 取均值。标准差包含不同场景和规模的差异。

{result_table(summ[:3],'common3_')}

![同机对比](comparison.png)

### 实例覆盖与解释

|地图|台数|DB-CAR|LaCAM|LaCAM* PIBT|LaCAM* Swap|前三者共同成功数|
|---|---:|---:|---:|---:|---:|---:|
{chr(10).join(scale_lines)}

三方共同成功的各地图 50/100 台样本数依次为 {coverage}。若某一档共同成功数为零，该档只比较成功率与总耗时。总平均工期受不同地图路径长度影响，应结合分组表和下界差距解读。

DB-CAR 有 {summ[0]['hits']} 次最终工期等于静态最短路下界，其中 {init} 次初解已达下界。仅能据此证明对应实例的工期最优。重规划模块的独立收益以原高密度配对消融为依据。成功率的分母保留未获得路径的运行，未解实例的质量与首解时间留空。

## 四配置补充结果

加入组员二的 Swap 变体后，质量与首解时间按四方共同成功的 {n4} 次重算。不能将这里的质量均值与上表直接相减。

{result_table(summ,'common4_')}

## 时间与验解

统一由 perf_counter 测量一次求解函数从调用到返回的时间。每次墙钟上限 5 秒，含距离计算及搜索，不含文件读取、外部格式转换、返回后的统一回放与写盘。内部必要检查保留。采用循环检查，保留实际超限时间，最长实测 {max(float(r['runtime_s']) for r in raw):.4f} 秒。成功要求首次发现解不晚于 5 秒且返回路径合法。首解记录点仍有实现差异，DB-CAR 为内部首次验证后，LaCAM 为还原完路径，LaCAM* 为搜索首次发现目标配置。LaCAM* 在内存记录原始 info 事件，避免终端输出影响计时。最终取回的路径用于评价，不把内部 cost 当成 SOC。

首次试跑发现 NumPy 随机模块延迟加载占用约 4.99 秒。试跑整批排除，正式计时前统一初始化随机数模块，没有预先求解实例或缓存距离。原始输入、代码哈希见 [环境记录](environment.json)。两套验证分别核对合法移动、顶点冲突、反向边冲突与终点永久占位，按最终稳定到达重算工期和 SOC，独立 BFS 计算下界。

## 复核文件

[逐次记录](metrics.csv) · [汇总](summary.csv) · [按规模](by_scale.csv) · [按场景](by_scene.csv) · [矢量图](comparison.pdf)

原始 JSON 按实例序号和配置保存，metrics.csv 的 file 和 sha256 对应每次运行。common3 为前三种方法的交集，common4 为全部四配置交集。复核时运行 python fair_check.py 和 python fair_report.py。安装与新批次命令见 README。
"""
(d/'report.md').write_text(out,encoding='utf-8')
