"""Publication artifacts from the verified CSV summaries; matplotlib is optional."""
import csv
from pathlib import Path
import sys

# Optional local-only plotting dependencies, no change to the solver environment.
sys.path.insert(0, str(Path(__file__).resolve().parent/".plotdeps"))
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def main():
    root = Path(sys.argv[1])
    rows = list(csv.DictReader((root/"summary.csv").open(encoding="utf-8-sig")))
    active = sorted({(r["map"],r["scenario"],r["agents"]) for r in rows if int(r["active_runs"])>0})
    if not active:
        raise RuntimeError("No optimization-active cases to plot")
    variants = ["enhanced","no_cache","no_bottleneck","enhanced_spatial","fixed_k4","fixed_k8","fixed_k16"]
    labels = ["Full","No cache","No bottleneck","Spatial","k=4","k=8","k=16"]
    lookup = {(r["map"],r["scenario"],r["agents"],r["variant"]): r for r in rows}
    fig, axes = plt.subplots(len(active),1,figsize=(10,3*len(active)),squeeze=False)
    fig2, axes2 = plt.subplots(len(active),1,figsize=(8,3*len(active)),squeeze=False)
    for index, key in enumerate(active):
        ax = axes[index,0]
        batch = [lookup[*key,v] for v in variants]
        means = [float(r["makespan_mean"]) if r["makespan_mean"] else np.nan for r in batch]
        errors = [float(r["makespan_std"] or 0) for r in batch]
        colors = ["#2563eb"]+["#94a3b8"]*6
        ax.bar(range(7),means,yerr=errors,capsize=3,color=colors,width=0.7)
        ax.set_xticks(range(7),labels)
        ax.set_ylabel("Final makespan")
        ax.set_title(f"{key[0]} / scenario {key[1]} / N={key[2]} / valid seeds {batch[0]['valid']}/{batch[0]['runs']}")
        ax.grid(axis="y",alpha=0.2)
        ax.set_axisbelow(True)
        ax2 = axes2[index,0]
        ks = [4,8,16]
        selected = [lookup[*key,"fixed_k"+str(k)] for k in ks]
        ax2.errorbar(ks,[float(r["makespan_mean"]) if r["makespan_mean"] else np.nan for r in selected],
                     yerr=[float(r["makespan_std"] or 0) for r in selected],fmt="o-",capsize=4,label="Fixed size")
        ax2.axhline(means[0],ls="--",color="#2563eb",label="Adaptive full")
        ax2.axhspan(means[0]-errors[0],means[0]+errors[0],color="#2563eb",alpha=0.08)
        ax2.set_xticks(ks)
        ax2.set_xlabel("Requested neighborhood size k")
        ax2.set_ylabel("Final makespan")
        ax2.set_title(f"{key[0]} / scenario {key[1]} / N={key[2]} / valid seeds {batch[0]['valid']}/{batch[0]['runs']}")
        ax2.grid(alpha=0.2)
        ax2.legend()
    fig.suptitle("Ablation: mean and sample SD across available seeds",y=1.0)
    fig2.suptitle("Neighborhood sensitivity: common starts and budgets",y=1.0)
    for figure,name in [(fig,"ablation"),(fig2,"k_sensitivity")]:
        figure.tight_layout()
        figure.savefig(root/(name+".png"),dpi=180,bbox_inches="tight")
        figure.savefig(root/(name+".pdf"),bbox_inches="tight")
        plt.close(figure)
    print("Saved PNG/PDF figures for",len(active),"active cases")


if __name__ == "__main__":
    main()
