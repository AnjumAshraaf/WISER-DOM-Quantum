"""
Shared modelling helpers for DOM baselines and optimization.

Builds the lookups every solver needs:
  - candidate alternate DCs per order (from shipping zip->plant coverage)
  - shipping cost per (order-zip, DC)
  - an inventory pool per (DC, SKU)

All quantities are converted to *base units* for inventory feasibility, then
reported back in *cases* (the unit COF / fill-rate is measured in).

Assumptions are documented inline and surfaced in ASSUMPTIONS for the report.
"""
from __future__ import annotations
import pandas as pd
import numpy as np

ASSUMPTIONS = [
    "Inventory pool per (DC, SKU) = peak Available_inventory over the planning "
    "horizon (a single sourceable pool; daily replenishment is NOT modelled in "
    "the baseline — the time-phased MILP can add it).",
    "Ordered base units = OrderedQty_converted * ProductPlanningUnitsPerCase.",
    "A DC can serve an order's SKU only if it carries inventory for that SKU "
    "(proxy for the 'SKU must be in the alternate DC forecast' rule).",
    "Shipping cost is per load, looked up by (order ZipCode, DC) from the "
    "shipping table; orders whose (zip, DC) pair is absent are not candidates.",
    "Objective (net value) = captured revenue - shipping cost. Unfilled demand "
    "is an implicit lost-sale penalty (its revenue is simply not captured).",
    "Divert eligibility: COF gain >= 5 percentage points AND >= 100 additional "
    "cases filled at the alternate DC (from the DOM equations doc).",
    "Dock capacity: 1 order = 1 dock appointment; a DC's Dock_Remaining caps "
    "how many diverts it can absorb.",
]

DIVERT_MIN_COF_GAIN = 0.05   # +5 percentage points
DIVERT_MIN_CASES    = 100    # +100 cases


def build_inventory_pool(cap: pd.DataFrame) -> dict:
    """(DC, SKU) -> peak available inventory in base units over the horizon."""
    pool = (cap.groupby(["LocationID", "MaterialID"])["Available_inventory"]
               .max().to_dict())
    return pool


def build_shipping_lookup(ship: pd.DataFrame) -> dict:
    """(TargetZip, Plant) -> shipping cost per load."""
    s = ship.dropna(subset=["TargetZip", "Plant"]).copy()
    s["TargetZip"] = s["TargetZip"].astype(int)
    s["Plant"] = s["Plant"].astype(int)
    # if a (zip, plant) repeats, keep the cheapest
    return s.groupby(["TargetZip", "Plant"])["Shipping_Cost"].min().to_dict()


def candidate_dcs_by_zip(ship: pd.DataFrame) -> dict:
    """order ZipCode -> set of DCs that can ship to it."""
    s = ship.dropna(subset=["TargetZip", "Plant"]).copy()
    s["TargetZip"] = s["TargetZip"].astype(int)
    s["Plant"] = s["Plant"].astype(int)
    return s.groupby("TargetZip")["Plant"].apply(lambda x: set(x)).to_dict()


def build_dock_remaining(dock: pd.DataFrame) -> dict:
    """DC -> total remaining dock appointments over the horizon (baseline budget)."""
    d = dock.copy()
    d["Dock_Remaining"] = pd.to_numeric(d["Dock_Remaining"], errors="coerce").fillna(0)
    return d.groupby("Plant")["Dock_Remaining"].sum().clip(lower=0).to_dict()


def order_lines(orders: pd.DataFrame) -> pd.DataFrame:
    """One row per (order, SKU) with the fields the scorers need, base units resolved."""
    df = orders.copy()
    upc = pd.to_numeric(df["ProductPlanningUnitsPerCase"], errors="coerce").fillna(1.0)
    df["units_per_case"] = upc.replace(0, 1.0)
    df["ordered_cases"]  = pd.to_numeric(df["OrderedQty_converted"], errors="coerce").fillna(0)
    df["ordered_units"]  = df["ordered_cases"] * df["units_per_case"]
    df["line_revenue"]   = pd.to_numeric(df["Order_SKU_Revenue"], errors="coerce").fillna(0)
    keep = ["LoadNumber", "Plant", "MaterialNumber", "ZipCode",
            "units_per_case", "ordered_cases", "ordered_units", "line_revenue",
            "is_focus_order"]
    keep = [c for c in keep if c in df.columns]
    return df[keep].rename(columns={"Plant": "default_dc", "MaterialNumber": "sku"})


def score_order_at_dc(lines: pd.DataFrame, dc: int, pool: dict) -> dict:
    """
    Score one order's lines if fulfilled at DC `dc`, given the current inventory
    `pool` (base units). Returns cases filled, COF, and captured revenue.
    Does NOT mutate the pool.
    """
    filled_cases = 0.0
    ordered_cases = 0.0
    captured_rev = 0.0
    for _, ln in lines.iterrows():
        avail_units = pool.get((dc, ln["sku"]), 0.0)
        fill_units  = min(ln["ordered_units"], avail_units)
        upc = ln["units_per_case"] or 1.0
        fill_cases  = fill_units / upc
        frac        = (fill_cases / ln["ordered_cases"]) if ln["ordered_cases"] else 0.0
        filled_cases  += fill_cases
        ordered_cases += ln["ordered_cases"]
        captured_rev  += ln["line_revenue"] * frac
    cof = filled_cases / ordered_cases if ordered_cases else 0.0
    return {"filled_cases": filled_cases, "ordered_cases": ordered_cases,
            "cof": cof, "captured_revenue": captured_rev}


def consume_pool(lines: pd.DataFrame, dc: int, pool: dict) -> None:
    """Decrement the inventory pool for serving these lines at `dc` (mutates pool)."""
    for _, ln in lines.iterrows():
        key = (dc, ln["sku"])
        avail = pool.get(key, 0.0)
        pool[key] = max(0.0, avail - min(ln["ordered_units"], avail))


def _ship(ship_cost: dict, zipcode, dc) -> float:
    """Shipping cost for (zip, DC); NaN if no lane exists."""
    return ship_cost.get((int(zipcode), int(dc)), np.nan)


def fill_detail(g: pd.DataFrame, dc: int, pool: dict) -> dict:
    """Fill detail for order-group g at DC dc on a pool snapshot (no mutation)."""
    per_sku = {}
    filled_cases = ordered_cases = captured = 0.0
    for _, ln in g.iterrows():
        a = pool.get((dc, ln["sku"]), 0.0)
        fu = min(ln["ordered_units"], a)
        upc = ln["units_per_case"] or 1.0
        per_sku[ln["sku"]] = per_sku.get(ln["sku"], 0.0) + fu
        fc = fu / upc
        frac = fc / ln["ordered_cases"] if ln["ordered_cases"] else 0.0
        filled_cases += fc; ordered_cases += ln["ordered_cases"]
        captured += ln["line_revenue"] * frac
    cof = filled_cases / ordered_cases if ordered_cases else 0.0
    return dict(per_sku=per_sku, cof=cof, filled_cases=filled_cases,
                ordered_cases=ordered_cases, captured=captured)


def build_divert_instance(orders: pd.DataFrame, cap: pd.DataFrame,
                          ship: pd.DataFrame, dock: pd.DataFrame) -> dict:
    """
    Assemble the DOM divert-decision instance shared by the MILP (NB03) and the
    QUBO/quantum track (NB04). Returns base (per-order default detail), the
    eligible-alternate options table `alt`, the post-non-focus inventory `avail`,
    the non-focus aggregate, and dock budgets. Same basis as the reconciled scorecard.
    """
    orders = orders.copy()
    orders["is_focus_order"] = orders["LoadNumber"].isin(
        orders.loc[orders["IsInvAvail"].eq("N"), "LoadNumber"].unique())
    lines = order_lines(orders)
    lines["ZipCode"] = pd.to_numeric(lines["ZipCode"], errors="coerce")
    focus_groups    = {ld: g for ld, g in lines[lines.is_focus_order].groupby("LoadNumber")}
    nonfocus_groups = {ld: g for ld, g in lines[~lines.is_focus_order].groupby("LoadNumber")}

    ship_cost = build_shipping_lookup(ship)
    cand_zip  = candidate_dcs_by_zip(ship)
    dock_rem  = build_dock_remaining(dock)

    pool = build_inventory_pool(cap)
    nonfocus = allocate_default(nonfocus_groups, pool, ship_cost)
    avail = dict(pool)

    # Step 1: Baseline-A per-order default value (sequential, depletion-aware)
    poolA = dict(avail)
    base = {}
    for ld, g in focus_groups.items():
        dc0 = int(g["default_dc"].iloc[0]); zipc = g["ZipCode"].iloc[0]
        if pd.isna(zipc):
            continue
        d = fill_detail(g, dc0, poolA); consume_pool(g, dc0, poolA)
        c0 = ship_cost.get((int(zipc), dc0), 0.0)
        d.update(dc=dc0, zip=int(zipc), shipping=c0, net=d["captured"] - c0)
        base[ld] = d

    # Step 2: eligible alternate options (gain > 0 and passes the divert rule)
    alts = []
    for ld, g in focus_groups.items():
        if ld not in base:
            continue
        dc0 = base[ld]["dc"]; zipc = base[ld]["zip"]
        cof0 = base[ld]["cof"]; fc0 = base[ld]["filled_cases"]
        for dc in cand_zip.get(zipc, set()):
            if dc == dc0:
                continue
            c = ship_cost.get((zipc, dc), np.nan)
            if np.isnan(c):
                continue
            a = fill_detail(g, dc, avail)
            gain = (a["captured"] - c) - base[ld]["net"]
            if (gain > 0 and (a["cof"] - cof0) >= DIVERT_MIN_COF_GAIN
                    and (a["filled_cases"] - fc0) >= DIVERT_MIN_CASES):
                alts.append(dict(ld=ld, dc=dc, per_sku=a["per_sku"], cof=a["cof"],
                                 filled_cases=a["filled_cases"], ordered_cases=a["ordered_cases"],
                                 captured=a["captured"], shipping=c, gain=gain))
    alt = pd.DataFrame(alts)
    return dict(base=base, alt=alt, avail=avail, nonfocus=nonfocus,
                dock_rem=dock_rem, focus_groups=focus_groups)


def allocate_default(groups: dict, pool: dict, ship_cost: dict) -> dict:
    """
    Serve every order in `groups` (dict: LoadNumber -> line DataFrame) at its
    default DC on the live `pool` (mutates pool). Returns aggregate metrics.
    Used for both the non-focus footprint and Baseline A.
    """
    rev = ship = filled = ordered = 0.0
    n = 0
    for ld, g in groups.items():
        dc = int(g["default_dc"].iloc[0]); zipc = g["ZipCode"].iloc[0]
        if pd.isna(zipc):
            continue
        s = score_order_at_dc(g, dc, pool); consume_pool(g, dc, pool)
        cost = _ship(ship_cost, zipc, dc)
        rev += s["captured_revenue"]; ship += (0.0 if np.isnan(cost) else cost)
        filled += s["filled_cases"]; ordered += s["ordered_cases"]; n += 1
    return {"n_orders": n, "captured_revenue": rev, "total_shipping_cost": ship,
            "filled_cases": filled, "ordered_cases": ordered}


def greedy_reassign(focus_groups: dict, pool: dict, ship_cost: dict,
                    cand_zip: dict, dock_budget: dict):
    """Generator of decision dicts (one per focus order). See below."""
    """
    Greedy sequential divert of focus orders on the live `pool` (mutates pool +
    dock_budget). Orders are processed by best potential net-value gain first.
    Returns one decision dict per focus order.
    """
    def best_gain(ld):
        g = focus_groups[ld]
        dc0 = int(g["default_dc"].iloc[0]); zipc = g["ZipCode"].iloc[0]
        if pd.isna(zipc):
            return -np.inf
        d = score_order_at_dc(g, dc0, pool)
        d_cost = _ship(ship_cost, zipc, dc0)
        d_nv = d["captured_revenue"] - (0.0 if np.isnan(d_cost) else d_cost)
        best = -np.inf
        for dc in cand_zip.get(int(zipc), set()):
            if dc == dc0:
                continue
            s = score_order_at_dc(g, dc, pool); c = _ship(ship_cost, zipc, dc)
            if np.isnan(c):
                continue
            best = max(best, (s["captured_revenue"] - c) - d_nv)
        return best

    for ld in sorted(focus_groups, key=best_gain, reverse=True):
        g = focus_groups[ld]
        dc0 = int(g["default_dc"].iloc[0]); zipc = g["ZipCode"].iloc[0]
        if pd.isna(zipc):
            continue
        dscore = score_order_at_dc(g, dc0, pool)
        d_cost = _ship(ship_cost, zipc, dc0)
        d_nv = dscore["captured_revenue"] - (0.0 if np.isnan(d_cost) else d_cost)

        best = None
        for dc in cand_zip.get(int(zipc), set()):
            if dc == dc0 or dock_budget.get(dc, 0) < 1:
                continue
            s = score_order_at_dc(g, dc, pool); cost = _ship(ship_cost, zipc, dc)
            if np.isnan(cost):
                continue
            nv = s["captured_revenue"] - cost
            cof_gain = s["cof"] - dscore["cof"]
            cases_gain = s["filled_cases"] - dscore["filled_cases"]
            if (cof_gain >= DIVERT_MIN_COF_GAIN and cases_gain >= DIVERT_MIN_CASES
                    and nv > d_nv and (best is None or nv > best["net_value"])):
                best = {"dc": dc, "net_value": nv, "shipping_cost": cost, "cof": s["cof"],
                        "filled_cases": s["filled_cases"], "captured_revenue": s["captured_revenue"],
                        "cof_gain": cof_gain, "cases_gain": cases_gain}

        if best is not None:
            consume_pool(g, best["dc"], pool); dock_budget[best["dc"]] -= 1
            rec = {**best, "diverted": True}
        else:
            consume_pool(g, dc0, pool)
            rec = {"dc": dc0, "net_value": d_nv, "shipping_cost": (0.0 if np.isnan(d_cost) else d_cost),
                   "cof": dscore["cof"], "filled_cases": dscore["filled_cases"],
                   "captured_revenue": dscore["captured_revenue"],
                   "cof_gain": 0.0, "cases_gain": 0.0, "diverted": False}
        yield {"LoadNumber": ld, "default_dc": dc0,
               "ordered_cases": dscore["ordered_cases"], **rec}
