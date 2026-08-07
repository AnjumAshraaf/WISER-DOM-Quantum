"""
Build the two case figures from the results CSVs (no re-solving).

  figures/case1_normal.png       Case 1 — NORMAL world:     4 KPIs x 5 methods, per-seed points
  figures/case2_disruption.png   Case 2 — DISRUPTION world: 4 KPIs x 5 methods, per-seed points

Both figures show the SAME five methods and the SAME four KPIs, so the price of robustness
(Case 1, calm) and the value of robustness (Case 2, disrupted) read side by side.
Run:  python run_compare.py   (writes the results/ CSVs, then calls this)  or  python make_figures.py
"""
import os
import numpy as np, pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

HERE = os.path.dirname(os.path.abspath(__file__))
FIG = os.path.join(HERE, "figures"); os.makedirs(FIG, exist_ok=True)

METHODS = ["Greedy", "MILP (nominal)", "Quantum-classical (nominal)",
           "DRO (exact CVaR-MILP)", "WS-DRO (quantum-classical)"]
LABELS = ["Greedy", "MILP\n(nominal)", "Q-classical\n(nominal)", "DRO\n(exact)", "WS-DRO\n(Q-classical)"]
# non-robust methods muted (grey/blue/teal), robust methods saturated (green + red accent)
COLORS = ["#9aa3ad", "#3b6ea5", "#0d8f8f", "#2f9e57", "#d1495b"]
ALPHAS = [0.85, 0.85, 0.85, 0.9, 1.0]
ROBUST = [3, 4]                                    # indices of the robust methods
plt.rcParams.update({"font.size": 10, "axes.titlesize": 10.5, "axes.edgecolor": "#4b5563",
                     "axes.linewidth": 0.8, "figure.dpi": 130})

COST_PANELS = [("cvar_cost", "cvar_mean", "cvar_std", "Robustness — worst-case cost\n(CVaR of cost, $K)", 1e3, "↓ better"),
               ("mean_cost", "cost_mean", None, "Mean cost ($K)", 1e3, "↓ better"),
               ("fill_rate", "fill_mean", None, "Fill rate (COF, %)", 0.01, "↑ better"),
               ("shipping", "ship_mean", None, "Shipping ($K)", 1e3, "↓ better")]

# Nestle-scorecard KPIs (reporting only) — service lift, value, fill-rate fines, service distance
NESTLE_PANELS = [("cof_increase", "cofinc_mean", "cofinc_std", "COF increase vs do-nothing (pp)", 0.01, "↑ better"),
                 ("net_saving", "saving_mean", "saving_std", "Net saving vs do-nothing ($K)", 1e3, "↑ better"),
                 ("fine_exposure", "fine_mean", "fine_std", "Fill-penalty exposure ($)", 1, "↓ better"),
                 ("avg_distance", "dist_mean", None, "Avg ship distance (mi)", 1, "↓ better")]


def _panel(ax, agg, raw, rawcol, mcol, scol, title, sc, better):
    n = len(METHODS); xs = np.arange(n)
    # shade the robust-method group so the calm/disrupted comparison reads at a glance
    ax.axvspan(min(ROBUST) - 0.5, max(ROBUST) + 0.5, color="#f0efe9", zorder=0)
    vals = agg[mcol].values / sc
    err = (agg[scol].values / sc) if scol else None
    for i in range(n):
        ax.bar(i, vals[i], color=COLORS[i], alpha=ALPHAS[i], width=0.72, zorder=3,
               yerr=(err[i] if err is not None else None), capsize=3.5,
               error_kw=dict(ecolor="#374151", lw=1.0))
    seed_top = np.zeros(n)
    for i, meth in enumerate(METHODS):
        pts = raw.loc[raw.method == meth, rawcol].values / sc
        jit = np.linspace(-0.15, 0.15, len(pts)) if len(pts) > 1 else np.zeros(len(pts))
        ax.scatter(i + jit, pts, s=22, color="#1f2937", zorder=5, edgecolor="white", linewidth=0.5)
        seed_top[i] = pts.max() if len(pts) else vals[i]
    fmt = (lambda v: f"{v:,.0f}") if sc >= 1 else (lambda v: f"{v:.1f}")
    bar_top = vals + (err if err is not None else 0)
    pad = 0.035 * np.nanmax(np.abs(np.r_[bar_top, seed_top])) or 0.5
    for i, v in enumerate(vals):
        ax.text(i, max(bar_top[i], seed_top[i]) + pad, fmt(v), ha="center", va="bottom",
                fontsize=8.3, fontweight="bold")
    ax.set_xticks(xs); ax.set_xticklabels(LABELS, fontsize=7.6)
    ax.set_title(title, fontsize=9.6)
    if better:
        ax.text(0.02, 0.98, better, transform=ax.transAxes, fontsize=8, color="#6b7280", va="top")
    ax.text((min(ROBUST) + max(ROBUST)) / 2, 0.965, "robust", transform=ax.get_xaxis_transform(),
            ha="center", va="top", fontsize=7.5, color="#9a8f70", style="italic")
    ax.margins(y=0.22)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.grid(axis="y", alpha=0.22, zorder=1); ax.set_xlim(-0.6, n - 0.4)


def four_panel(summary_csv, results_csv, panels, suptitle, outfile):
    agg = pd.read_csv(summary_csv).set_index("method").loc[METHODS].reset_index()
    raw = pd.read_csv(results_csv)
    fig, axes = plt.subplots(1, 4, figsize=(15.2, 4.3))
    for ax, p in zip(axes, panels):
        _panel(ax, agg, raw, *p)
    handles = [Patch(facecolor="#f0efe9", label="robust methods (hedge uncertainty)"),
               plt.Line2D([0], [0], marker="o", color="w", markerfacecolor="#1f2937",
                          markeredgecolor="white", markersize=7, label="individual seed (3)")]
    fig.legend(handles=handles, loc="lower center", ncol=2, frameon=False, fontsize=8.5,
               bbox_to_anchor=(0.5, -0.03))
    fig.suptitle(suptitle, fontsize=10.6, y=1.02)
    fig.tight_layout(rect=(0, 0.02, 1, 1))
    fig.savefig(outfile, bbox_inches="tight"); plt.close(fig)
    print("wrote", outfile)


def case1():
    four_panel(os.path.join(HERE, "case1_normal/results/case1_summary.csv"),
               os.path.join(HERE, "case1_normal/results/case1_results.csv"), COST_PANELS,
               "Case 1 — NORMAL world (out-of-sample, 3 seeds):  the five methods tie on cost, worst-case cost and fill "
               "(within the seed spread); they differ only in shipping — the robust plans ship ~20–30% more (the price of robustness)",
               os.path.join(FIG, "case1_normal.png"))


def case2():
    four_panel(os.path.join(HERE, "case2_disruption/results/case2_summary.csv"),
               os.path.join(HERE, "case2_disruption/results/case2_results.csv"), COST_PANELS,
               "Case 2 — DISRUPTION world (out-of-sample, 3 seeds):  the robust hedging now pays off — CVaR and cost fall ~5% below the "
               "non-robust plans, and WS-DRO matches the exact DRO's robustness at lower shipping and ~3× the speed",
               os.path.join(FIG, "case2_disruption.png"))


def case1_nestle():
    four_panel(os.path.join(HERE, "case1_normal/results/case1_nestle_summary.csv"),
               os.path.join(HERE, "case1_normal/results/case1_nestle_results.csv"), NESTLE_PANELS,
               "Case 1 — NORMAL world · Nestlé scorecard KPIs (out-of-sample, 3 seeds):  every method beats do-nothing on fill, net value "
               "and fines; the robust plans win service and fines by diverting more — the trade-off is longer distance",
               os.path.join(FIG, "case1_nestle.png"))


def case2_nestle():
    four_panel(os.path.join(HERE, "case2_disruption/results/case2_nestle_summary.csv"),
               os.path.join(HERE, "case2_disruption/results/case2_nestle_results.csv"), NESTLE_PANELS,
               "Case 2 — DISRUPTION world · Nestlé scorecard KPIs (out-of-sample, 3 seeds):  under stress the robust plans keep the "
               "biggest fill lift and net saving and the lowest fines, again trading longer distance",
               os.path.join(FIG, "case2_nestle.png"))


if __name__ == "__main__":
    for fn in (case1, case2, case1_nestle, case2_nestle):   # a missing CSV just skips that figure
        try:
            fn()
        except FileNotFoundError as e:
            print("skip", fn.__name__, "-", e)
    print("done")
