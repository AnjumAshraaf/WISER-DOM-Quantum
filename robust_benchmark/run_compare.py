"""
Unified benchmark — ALL methods, BOTH cases, on one common Nestle instance.

We build a single tractable divert instance (the 20 highest-revenue focus orders from
the Nestle data, where the exact CVaR-DRO is solvable), fit FIVE methods once per seed,
then score every plan on TWO out-of-sample worlds with the SAME four KPIs:

  Case 1 — NORMAL world      inventory ~ forecast, demand ~ forecast   (calm)
  Case 2 — DISRUPTION world  inventory x0.62, demand x1.12             (shortfall + surge)

Methods
  Greedy                       myopic one-pass reassignment (nominal cost)   — heuristic, non-robust
  MILP (nominal)               exact net-value MILP on the forecast          — optimal, non-robust
  Quantum-classical (nominal)  QUBO/QAOA-refined min expected cost           — quantum, non-robust
  DRO (exact CVaR-MILP)        exact two-stage CVaR MILP over belief         — classical, robust
  WS-DRO (quantum-classical)   Wasserstein CVaR-DRO + QUBO/QAOA refiner      — quantum, robust

KPIs (all four, both cases): robustness = worst-case cost (CVaR), mean cost, fill rate, shipping.
Writes case1_normal/results/ and case2_disruption/results/ (per-seed + mean/std summaries).
"""
import sys, os, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))
import numpy as np, pandas as pd
import dom_dro, dom_data

HERE = os.path.dirname(os.path.abspath(__file__))
OUT1 = os.path.join(HERE, "case1_normal", "results")
OUT2 = os.path.join(HERE, "case2_disruption", "results")
os.makedirs(OUT1, exist_ok=True); os.makedirs(OUT2, exist_ok=True)

SEEDS = [1, 2, 3]
S_BELIEF, S_EVAL, ALPHA, RADIUS = 20, 40, 0.2, 0.08
BELIEF_STRESS = dict(inv_scale=0.90, demand_scale=1.05)   # robust planner's mild-stress belief
CALM = dict(inv_scale=1.00, demand_scale=1.00)            # Case 1 realised world
DISRUPT = dict(inv_scale=0.62, demand_scale=1.12)         # Case 2 realised world

METHODS = ["Greedy", "MILP (nominal)", "Quantum-classical (nominal)",
           "DRO (exact CVaR-MILP)", "WS-DRO (quantum-classical)"]


def greedy_plan(inst, nominal):
    """Myopic one-pass reassignment: for each order pick the DC that most lowers the
    (global) nominal cost given the current plan — a cheap heuristic, non-robust."""
    z = dom_dro.default_pattern(inst).copy()
    for o in inst.orders:
        js = [inst.var_index[(o, d)] for d in inst.shortlist[o]]
        best_j, best_c = js[0], np.inf
        for j in js:
            zt = z.copy()
            for k in js:
                zt[k] = 0.0
            zt[j] = 1.0
            c = dom_dro.cost(inst, zt, nominal)
            if c < best_c - 1e-9:
                best_c, best_j = c, j
        for k in js:
            z[k] = 0.0
        z[best_j] = 1.0
    return z


def mean_scenario(inst, scen):
    """Expected-value forecast = mean inventory/demand over the belief scenarios (SAA point)."""
    a, d = {}, {}
    for s in scen:
        for k, v in s["avail"].items():
            a[k] = a.get(k, 0.0) + v / len(scen)
        for k, v in s["demand"].items():
            d[k] = d.get(k, 0.0) + v / len(scen)
    return {"avail": a, "demand": d,
            "total_revenue": sum(inst.rev_per_unit[k] * v for k, v in d.items())}


def fit_plans(inst, sd):
    """Fit all five plans once for a given seed; return {method: (z, fit_seconds)}.

    Fairness: every method trains on the SAME belief sample.  The non-robust methods
    optimise its expected value (SAA/EVP); the robust methods optimise its CVaR (+ Wasserstein
    ball).  This is the standard SAA-vs-DRO comparison — the nominal baseline is not handicapped.
    """
    belief = dom_dro.make_scenarios(inst, S=S_BELIEF, seed=sd, **BELIEF_STRESS)
    nominal = mean_scenario(inst, belief)
    plans = {}

    t = time.time(); z = greedy_plan(inst, nominal); plans["Greedy"] = (z, time.time() - t)

    t = time.time(); z = dom_dro.solve_nominal_milp(inst, nominal, mode="aon")["z"]
    plans["MILP (nominal)"] = (z, time.time() - t)

    t = time.time()
    z = dom_dro.robust_solve(inst, [nominal], alpha=1.0, radius=0.0, quantum=True, seed=sd)["z"]
    plans["Quantum-classical (nominal)"] = (z, time.time() - t)

    mr = dom_dro.solve_robust_milp(inst, belief, ALPHA, mode="aon", time_limit=120)
    z = mr["z"] if mr["z"] is not None else dom_dro.default_pattern(inst)
    plans["DRO (exact CVaR-MILP)"] = (z, mr["solve_time"])

    t = time.time()
    z = dom_dro.robust_solve(inst, belief, ALPHA, RADIUS, quantum=True, seed=sd)["z"]
    plans["WS-DRO (quantum-classical)"] = (z, time.time() - t)
    return plans


def summarize(rows, out_csv_results, out_csv_summary):
    df = pd.DataFrame(rows)
    df.to_csv(out_csv_results, index=False)
    agg = df.groupby("method").agg(
        cvar_mean=("cvar_cost", "mean"), cvar_std=("cvar_cost", "std"),
        cost_mean=("mean_cost", "mean"), fill_mean=("fill_rate", "mean"),
        ship_mean=("shipping", "mean"), rt_mean=("runtime_s", "mean")).reset_index()
    agg = agg.set_index("method").loc[METHODS].reset_index()
    agg.to_csv(out_csv_summary, index=False)
    return agg


# ---------------------------------------------------------------------------
# Nestle-scorecard KPIs (reporting only — computed from the SAME plans, no re-optimisation)
#   cof_increase : Customer-Order-Fill lift vs the do-nothing baseline   (COF_Increase)
#   net_saving   : net value gained vs do-nothing = captured rev - shipping  (Net_Cost/Saving)
#   fine_exposure: expected fill-rate fines from orders below FillRateThreshold (Additional_Fines)
#   avg_distance : mean ship distance of the chosen DC per focus order   (DivertedDCDistance)
# ---------------------------------------------------------------------------
def build_aux(orders, ship):
    """Distance lookup (zip,dc)->miles and per-order penalty schedule from the raw data."""
    s = ship.dropna(subset=["TargetZip", "Plant"]).copy()
    s["TargetZip"] = s["TargetZip"].astype(int); s["Plant"] = s["Plant"].astype(int)
    dist_lu = s.groupby(["TargetZip", "Plant"])["Distance"].min().to_dict()
    cols = ["FillRateThreshold", "FixedPenalty", "MinimumPenalty", "MaximumPenalty"]
    have = [c for c in cols if c in orders.columns]
    pen_lu = {}
    for ld, grp in orders.dropna(subset=["LoadNumber"]).groupby("LoadNumber"):
        row = {}
        for c in have:
            v = pd.to_numeric(grp[c], errors="coerce").dropna()
            row[c] = float(v.iloc[0]) if len(v) else 0.0
        pen_lu[ld] = row
    return dist_lu, pen_lu


def baseline_stats(inst, scenarios, z_base):
    """Per-scenario COF and net value of the do-nothing plan (baseline for the lifts)."""
    cof, nv = [], []
    for sc in scenarios:
        rc = dom_dro.recourse(inst, z_base, sc)
        ordd = sum(sc["demand"].get((o, s), 0.0) for o in inst.orders for s in inst.order_skus[o])
        cof.append(sum(rc["order_filled"].values()) / ordd if ordd else 0.0)
        nv.append(dom_dro.net_value(inst, z_base, sc))
    return np.array(cof), np.array(nv)


def nestle_kpis(inst, z, scenarios, dist_lu, pen_lu, z_base, base):
    base_cof, base_nv = base
    # distance + diverts are functions of z only
    chosen, dists = {}, []
    for o in inst.orders:
        for d in inst.shortlist[o]:
            if z[inst.var_index[(o, d)]] > 0.5:
                chosen[o] = d; break
        dd = dist_lu.get((inst.zip_of[o], chosen.get(o)), np.nan)
        if not np.isnan(dd):
            dists.append(dd)
    n_div = sum(1 for o in inst.orders if chosen.get(o) != inst.default_dc[o])
    cof, save, fine = [], [], []
    for sc in scenarios:
        rc = dom_dro.recourse(inst, z, sc)
        ordered = {o: sum(sc["demand"].get((o, s), 0.0) for s in inst.order_skus[o]) for o in inst.orders}
        tot = sum(ordered.values())
        cof.append(sum(rc["order_filled"].values()) / tot if tot else 0.0)
        save.append(dom_dro.net_value(inst, z, sc))
        f = 0.0
        for o in inst.orders:
            p = pen_lu.get(o, {}); thr = p.get("FillRateThreshold", 0.0)
            if thr <= 0 or ordered[o] <= 0:
                continue
            if rc["order_filled"][o] / ordered[o] < thr:                 # missed the fill threshold
                fee = max(p.get("FixedPenalty", 0.0), p.get("MinimumPenalty", 0.0))
                mx = p.get("MaximumPenalty", 0.0)
                f += min(fee, mx) if mx > 0 else fee
        fine.append(f)
    return {"cof_increase": float(np.mean(cof) - base_cof.mean()),
            "net_saving": float(np.mean(np.array(save) - base_nv)),
            "fine_exposure": float(np.mean(fine)), "avg_distance": float(np.mean(dists) if dists else 0.0),
            "n_diverts": n_div}


def summarize_nestle(rows, out_results, out_summary):
    df = pd.DataFrame(rows); df.to_csv(out_results, index=False)
    agg = df.groupby("method").agg(
        cofinc_mean=("cof_increase", "mean"), cofinc_std=("cof_increase", "std"),
        saving_mean=("net_saving", "mean"), saving_std=("net_saving", "std"),
        fine_mean=("fine_exposure", "mean"), fine_std=("fine_exposure", "std"),
        dist_mean=("avg_distance", "mean"), ndiv_mean=("n_diverts", "mean")).reset_index()
    agg = agg.set_index("method").loc[METHODS].reset_index()
    agg.to_csv(out_summary, index=False)
    return agg


def main():
    orders = dom_data.load("orders"); cap = dom_data.load("capacity"); ship = dom_data.load("shipping")
    inst = dom_dro.build_instance(orders, cap, ship, k_dc=5, min_alt_fill=0.30, max_orders=20)
    print(f"instance: {len(inst.orders)} focus orders | {inst.n_bin} binaries", flush=True)
    dist_lu, pen_lu = build_aux(orders, ship)
    z_base = dom_dro.default_pattern(inst)

    rows1, rows2, rows1n, rows2n = [], [], [], []
    for sd in SEEDS:
        print(f"--- seed {sd} : fitting {len(METHODS)} methods ---", flush=True)
        plans = fit_plans(inst, sd)
        calm = dom_dro.make_scenarios(inst, S=S_EVAL, seed=7000 + sd, **CALM)
        disr = dom_dro.make_scenarios(inst, S=S_EVAL, seed=5000 + sd, **DISRUPT)
        base1, base2 = baseline_stats(inst, calm, z_base), baseline_stats(inst, disr, z_base)
        for name in METHODS:
            z, rt = plans[name]
            k1 = dom_dro.plan_kpis(inst, z, calm, ALPHA)
            k2 = dom_dro.plan_kpis(inst, z, disr, ALPHA)
            rows1.append(dict(seed=sd, method=name, runtime_s=round(rt, 1), **k1))
            rows2.append(dict(seed=sd, method=name, runtime_s=round(rt, 1), **k2))
            rows1n.append(dict(seed=sd, method=name, **nestle_kpis(inst, z, calm, dist_lu, pen_lu, z_base, base1)))
            rows2n.append(dict(seed=sd, method=name, **nestle_kpis(inst, z, disr, dist_lu, pen_lu, z_base, base2)))
            print(f"  {name:28} calm CVaR ${k1['cvar_cost']:>9,.0f} | "
                  f"disrupt CVaR ${k2['cvar_cost']:>9,.0f}", flush=True)

    a1 = summarize(rows1, os.path.join(OUT1, "case1_results.csv"), os.path.join(OUT1, "case1_summary.csv"))
    a2 = summarize(rows2, os.path.join(OUT2, "case2_results.csv"), os.path.join(OUT2, "case2_summary.csv"))
    summarize_nestle(rows1n, os.path.join(OUT1, "case1_nestle_results.csv"), os.path.join(OUT1, "case1_nestle_summary.csv"))
    summarize_nestle(rows2n, os.path.join(OUT2, "case2_nestle_results.csv"), os.path.join(OUT2, "case2_nestle_summary.csv"))
    print("\n=== Nestle KPIs (reporting) — Case 1 calm / Case 2 disrupt (mean over seeds) ===", flush=True)
    for name in METHODS:
        r1 = [r for r in rows1n if r["method"] == name]; r2 = [r for r in rows2n if r["method"] == name]
        cof1 = 100 * np.mean([r["cof_increase"] for r in r1]); cof2 = 100 * np.mean([r["cof_increase"] for r in r2])
        fine1 = np.mean([r["fine_exposure"] for r in r1]); fine2 = np.mean([r["fine_exposure"] for r in r2])
        d = np.mean([r["avg_distance"] for r in r1])
        print(f"  {name:28} COF+ {cof1:4.2f}/{cof2:4.2f}pp | fine ${fine1:>6,.0f}/${fine2:>6,.0f} | dist {d:4.0f}mi", flush=True)
    for tag, a in [("CASE 1 — NORMAL (calm world)", a1), ("CASE 2 — DISRUPTION world", a2)]:
        print(f"\n=== {tag}: KPIs out-of-sample (mean +/- std over {len(SEEDS)} seeds) ===", flush=True)
        for _, r in a.iterrows():
            print(f"  {r['method']:28} CVaR ${r['cvar_mean']:>9,.0f} +/- {r['cvar_std']:>6,.0f} | "
                  f"cost ${r['cost_mean']:>9,.0f} | fill {r['fill_mean']:.3f} | "
                  f"ship ${r['ship_mean']:>8,.0f} | {r['rt_mean']:.0f}s", flush=True)

    # figures are built by the shared make_figures.py (reads the CSVs just written)
    import subprocess
    subprocess.run([sys.executable, os.path.join(HERE, "make_figures.py")])
    print("DONE", flush=True)


if __name__ == "__main__":
    main()
