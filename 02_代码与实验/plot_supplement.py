"""Create Chinese figures from the verified supplement tables."""
from pathlib import Path
import sys,csv
sys.path.insert(0,str(Path(__file__).resolve().parent/".plotdeps"))
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
plt.rcParams["font.family"]=next(f for f in ["Microsoft YaHei","SimHei","Noto Sans CJK SC","SimSun"] if f in {x.name for x in font_manager.fontManager.ttflist})
plt.rcParams["axes.unicode_minus"]=False
root=Path("results/supplement")
def table(name):
    with (root/(name+".csv")).open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))
def save(fig,name):
    for ax in fig.axes:
        ax.spines[["right","top"]].set_visible(False)
        ax.grid(axis="y",alpha=.18)
        ax.set_axisbelow(True)
    for ext in ["png","pdf"]:
        fig.savefig(root/(name+"."+ext),dpi=180,bbox_inches="tight")
    plt.close(fig)
a,b="#006e70","#b64b1e"
fig,axes=plt.subplots(1,2,figsize=(10,3.6),layout="constrained")
for j,(name,label,c) in enumerate([("random","随机图 250 台",a),("room","房间图 160 台",b)]):
    data=[r for r in table("budget_summary") if r["map"].startswith(name)]
    axes[0].bar([i+(j-.5)*.36 for i in range(5)],[int(r["valid"]) for r in data],width=.35,color=c,label=label)
    for i,r in enumerate(data):
        if r["mean"]:
            axes[1].errorbar(i+(j-.5)*.13,float(r["mean"]),yerr=float(r["sd"]) if r["sd"] else None,fmt="o",color=c,capsize=4)
            axes[1].annotate("n="+r["valid"],(i+(j-.5)*.13,float(r["mean"])),xytext=(5,3 if j else -12),textcoords="offset points",fontsize=8,color=c)
axes[0].set(ylim=(0,7.8),yticks=range(7),title="每档 6 次独立求解中的成功次数")
axes[0].legend(ncol=2,frameon=False,fontsize=9)
axes[1].set(title="成功样本工期（均值 ± 样本标准差）",ylabel="时间步",ylim=(40,109),xlim=(-.4,4.7))
for ax in axes:ax.set(xticks=range(5),xticklabels=[1,3,5,10,20],xlabel="端到端预算（秒）")
save(fig,"budget")
fig,(ax,bx)=plt.subplots(1,2,figsize=(11,3.8),layout="constrained")
pairs=table("paired")
diff=[int(r["diff"]) for r in pairs]
bars=ax.bar(range(8),diff,color=[a if d>=0 else b for d in diff])
ax.bar_label(bars,padding=3)
ax.axhline(0,color="grey",lw=.8)
ax.set(xticks=range(8),xticklabels=[r["scene"]+"/"+r["n"]+"/"+r["seed"] for r in pairs],ylabel="单选工期 − 全选工期（步）",title="正值表示全选工期更短",ylim=(-8,11),xlabel="房间图场景 / 数量 / 种子")
ax.tick_params(axis="x",labelrotation=42,labelsize=8)
trace=[r for r in table("accepted") if r["file"]=="run_0012" and 1.8<float(r["t"])<2.6]
for r in trace:
    bx.scatter(float(r["t"]),int(r["u"]),color=a,s=45)
    bx.annotate("C="+r["critical"],(float(r["t"]),int(r["u"])),xytext=(0,9),textcoords="offset points",ha="center")
bx.step([float(r["t"]) for r in trace],[int(r["u"]) for r in trace],where="post",color=a)
bx.set(title="房间图 21 / 120 / 0 的局部平台期",xlabel="求解时间（秒）",ylabel="工期（步）",ylim=(68.6,71.6),yticks=[69,70,71],xlim=(1.76,2.6))
save(fig,"critical")
