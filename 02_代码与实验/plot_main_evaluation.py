"""Static figures for the frozen end-to-end evaluation."""
import csv
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent/".plotdeps"))
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def main():
    root=Path("results/main_evaluation")
    rows=list(csv.DictReader((root/"case_summary.csv").open(encoding="utf-8-sig")))
    labels=[]
    for r in rows:
        short={"random":"Random","room":"Rooms","warehouse":"Warehouse"}[r["map"].split("-")[0]]
        scene=r["scenario"].split("-")[-1].split(".")[0]
        labels.append(f"{short} s{scene}\nN={r['agents']}")
    fig,axes=plt.subplots(2,1,figsize=(14,9))
    x=np.arange(len(rows))
    axes[0].bar(x,[int(r["valid"])/int(r["runs"])*100 for r in rows],color="#2563eb")
    axes[0].set_ylim(0,110)
    axes[0].set_ylabel("Valid solutions (%)")
    axes[0].set_title("Five-second total budget; all predefined runs retained")
    for j,r in enumerate(rows):
        axes[0].text(j,int(r["valid"])/int(r["runs"])*100+2,f"{r['valid']}/{r['runs']}",ha="center")
    axes[1].bar(x-0.18,[float(r["initial_makespan_mean"]) for r in rows],width=0.36,color="#94a3b8",label="Initial")
    axes[1].bar(x+0.18,[float(r["makespan_mean"]) for r in rows],width=0.36,color="#2563eb",label="Final",
                yerr=[float(r["makespan_std"] or 0) for r in rows],capsize=3)
    axes[1].set_ylabel("Makespan (successful runs only)")
    axes[1].set_title("Final mean and sample SD; no SD estimate for one valid seed")
    axes[1].legend()
    for ax in axes:
        ax.set_xticks(x,labels,rotation=35,ha="right")
        ax.grid(axis="y",alpha=0.2)
        ax.set_axisbelow(True)
    fig.tight_layout()
    for ext in ["png","pdf"]:
        fig.savefig(root/("main_metrics."+ext),dpi=170,bbox_inches="tight")
    plt.close(fig)
    details=[json.loads(p.read_text()) for p in root.glob("run_*.json")]
    fig,axes=plt.subplots(2,2,figsize=(11,7))
    for ax,(scene,n) in zip(axes.flat,[(21,120),(21,160),(22,120),(22,160)]):
        batch=[d for d in details if d["summary"]["map"].startswith("room")
               and d["summary"]["scenario"].endswith(f"-{scene}.scen") and d["summary"]["agents"]==n]
        for d in sorted(batch,key=lambda d:d["summary"]["seed"]):
            hist=d["result"]["history"]
            if hist:
                ax.step([e["seconds"] for e in hist]+[5],
                        [e["quality"][0] for e in hist]+[d["summary"]["makespan"]],
                        where="post",label=f"seed {d['summary']['seed']}")
        ax.set_title(f"Rooms scenario {scene}, N={n}")
        ax.set_xlim(0,5)
        ax.set_xlabel("Elapsed solver time (s)")
        ax.set_ylabel("Best feasible makespan")
        ax.grid(alpha=0.2)
        ax.legend()
    fig.suptitle("Individual anytime traces; gaps before the first feasible solution")
    fig.tight_layout()
    for ext in ["png","pdf"]:
        fig.savefig(root/("anytime_traces."+ext),dpi=170,bbox_inches="tight")
    print("Saved main metrics and individual anytime curves")


if __name__ == "__main__":
    main()
