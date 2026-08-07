"""Build the two case notebooks from the shared runner + results. Run: python build_case_notebooks.py"""
import nbformat as nbf
from nbformat.v4 import new_notebook, new_markdown_cell, new_code_cell


def md(s): return new_markdown_cell(s)
def co(s): return new_code_cell(s)


def write(nb, name):
    nb["metadata"] = {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                      "language_info": {"name": "python"}}
    with open(name, "w") as f:
        nbf.write(nb, f)
    print("wrote", name)


INTRO = """# {title}

**WISER × Nestlé Quantum + AI Challenge — DOM**

All five methods are fit **once** on one common Nestlé instance (the 20 highest-revenue focus
orders, where the exact CVaR-DRO is tractable), then scored **out-of-sample** on {world}, over 3
seeds. Case 1 and Case 2 differ *only* in the realised world, so the figures compare the identical
methods side by side.

| Method | Type |
|---|---|
| Greedy · MILP (nominal) · Quantum-classical (nominal) | non-robust |
| DRO (exact CVaR-MILP) · WS-DRO (quantum-classical) | **robust** |

Run `python ../run_compare.py` once to (re)generate both cases (~10 min)."""

CORE = """import os, pandas as pd
from IPython.display import Image, display
if not os.path.exists('results/{summary}'):
    os.system('python ../run_compare.py')
s = pd.read_csv('results/{summary}')
show = s.copy()
for c in ['cvar_mean','cvar_std','cost_mean','ship_mean']:
    show[c] = s[c].map(lambda v: f'${{v:,.0f}}')
show['fill_mean'] = (s['fill_mean']*100).round(1); show['rt_mean'] = s['rt_mean'].round(0)
display(show.rename(columns={{'cvar_mean':'CVaR','cvar_std':'CVaR±','cost_mean':'mean cost',
    'fill_mean':'fill %','ship_mean':'shipping','rt_mean':'fit s'}}))
if not os.path.exists('../figures/{fig}'):
    os.system('python ../make_figures.py')
display(Image('../figures/{fig}'))"""

NESTLE = """import pandas as pd
from IPython.display import Image, display
s = pd.read_csv('results/{nsummary}')
show = pd.DataFrame({{'method': s['method'],
    'COF+ (pp)': (s['cofinc_mean']*100).round(2),
    'net saving': s['saving_mean'].map(lambda v: f'${{v:,.0f}}'),
    'dist (mi)': s['dist_mean'].round(0),
    'diverts': s['ndiv_mean'].round(1),
    'fine $': s['fine_mean'].map(lambda v: f'${{v:,.0f}}')}})
display(show)
display(Image('../figures/{nfig}'))"""


def build(path, title, world, summary, fig, nsummary, nfig, core_take, nestle_take):
    nb = new_notebook(cells=[
        md(INTRO.format(title=title, world=world)),
        md("## Cost & robustness KPIs"),
        co(CORE.format(summary=summary, fig=fig)),
        md(core_take),
        md("## Nestlé-scorecard KPIs (reporting only — same plans, no re-optimisation)\n\n"
           "Computed directly from each plan against the Nestlé data: **COF increase** (`COF_Increase`), "
           "**net saving vs do-nothing** (`Net_Cost/Saving`), **average ship distance** (`DivertedDCDistance`), "
           "**diverts** (`IsDivert`), and **fill-penalty exposure** (`Additional_Fines`, a proxy using each order's "
           "`FillRateThreshold` + `FixedPenalty`)."),
        co(NESTLE.format(nsummary=nsummary, nfig=nfig)),
        md(nestle_take),
    ])
    write(nb, path)


build("case1_normal/case1_normal.ipynb", "Case 1 — Normal world",
      "a **calm** world (inventory and demand match the forecast, with normal noise)",
      "case1_summary.csv", "case1_normal.png", "case1_nestle_summary.csv", "case1_nestle.png",
      """### Takeaway — cost & robustness
- When nothing goes wrong the **five methods tie on cost, worst-case (CVaR) cost and fill** (within
  the seed spread). They separate only on **shipping**: the robust plans divert more, spending
  **~20–30% more** — the **price of robustness**, which buys little in the calm world.
- The **quantum-classical methods track their classical twins**; quantum offers **no speed
  advantage** at this scale, reported plainly.""",
      """### Takeaway — Nestlé scorecard
- Every method **lifts fill (COF) and net value vs do-nothing**, and **eliminates the baseline's
  fill-rate fines**. The robust plans move **more orders**, capturing slightly more — at **longer
  average distance** (alternate DCs are farther). That extra distance/shipping is the cost of the
  robustness that pays off in Case 2.""")

build("case2_disruption/case2_disruption.ipynb", "Case 2 — Disruption / failure / high demand",
      "a **disrupted** world (inventory ×0.62, demand ×1.12)",
      "case2_summary.csv", "case2_disruption.png", "case2_nestle_summary.csv", "case2_nestle.png",
      """### Takeaway — cost & robustness
- Under disruption the hedging **pays off**: the robust DRO/WS-DRO worst-case and mean cost fall
  **~5% below** the non-robust plans, and fill holds up. By calm→disruption degradation, **WS-DRO is
  the most resilient** (+32% CVaR vs +35–41%). The **quantum-classical WS-DRO matches the exact DRO's
  robustness at ~14% less shipping and ~3× the speed**, and runs where the exact CVaR-MILP becomes
  intractable at scale.
- The quantum layer (QUBO/QAOA) is the **portable interface**, not the source of the win — the
  robust formulation is. The genuine quantum opportunity is **QAE-accelerated risk evaluation** and
  the **routing** layer (see `report/literature/`).""",
      """### Takeaway — Nestlé scorecard
- Under stress the robust plans keep the **largest fill (COF) lift and net saving vs do-nothing** by
  diverting more aggressively, and hold fines at zero. The non-robust plans move fewer orders and
  give up more service — the same gap the cost/CVaR panels show.""")

print("done")
