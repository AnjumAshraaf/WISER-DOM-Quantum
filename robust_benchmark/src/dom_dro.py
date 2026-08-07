"""
S-QC-DRO / R-QC-DRO — Distributionally-robust divert optimisation for DOM.

This module adds a *robust* layer on top of the deterministic DOM model
(`dom_model.py`).  Instead of optimising the divert pattern against a single
inventory/demand forecast, it optimises the **CVaR** of cost over an empirical
scenario set — the finite-support form of a Wasserstein / phi-divergence
ambiguity set (max over a capped-simplex of scenario weights == CVaR_alpha).

Decision (first stage, binary):   z[o,d] = 1  ->  DC d is an eligible source for
                                   focus order o.  Multiple d per o == split.
Recourse (second stage, LP):      given z and a scenario s (realised inventory +
                                   demand), assign quantities to maximise captured
                                   revenue.  Lost sales are always allowed at the
                                   revenue penalty  ->  *relatively complete
                                   recourse*: the LP is feasible for every (z,s),
                                   so no feasibility cuts are ever needed and the
                                   empty pattern is ruled out by lost-sale cost,
                                   not by a constraint.  No penalty terms anywhere.

Cost form (equivalent to the repo's net value up to a constant):
    net_value(z,s) = TotalRevenue_s - cost(z,s),
    cost(z,s)      = shipping(z) + split_penalty(z) + lost_revenue_s(z).
Minimising worst-case CVaR of cost  <=>  maximising worst-case net value.

The recourse LP separates by SKU (for fixed z the SKUs are independent
transportation problems that only share the fixed pattern z), which is what keeps
per-scenario evaluation cheap enough to fit a surrogate and run the guarded loop.
"""
from __future__ import annotations
import numpy as np
import pandas as pd
from dataclasses import dataclass, field
from scipy.optimize import linprog
from scipy.sparse import csr_matrix

import dom_model

# ---------------------------------------------------------------------------
# Assumptions specific to the robust layer (surfaced in the report alongside
# dom_model.ASSUMPTIONS).
# ---------------------------------------------------------------------------
DRO_ASSUMPTIONS = [
    "Inventory scenarios are drawn from the empirical day-to-day spread of "
    "Available_inventory per (DC, SKU) across the ~32-date capacity horizon "
    "(median coefficient of variation ~0.29) — a data-driven ambiguity set.",
    "Demand scenarios perturb each order-SKU's ordered quantity by lognormal "
    "multiplicative noise (demand_cv); the single order snapshot carries no "
    "native demand distribution, so this is a declared modelling choice.",
    "Inventory-record accuracy applies a per-(DC,SKU) multiplicative haircut "
    "(mean 1, spread accuracy_cv) modelling book-vs-actual stock error, sampled "
    "jointly with the inventory-level scenario.",
    "Shipping is charged per opened (order, DC) arc: shipping(z)=sum s[o,d] z[o,d]. "
    "It is first-stage (deterministic in z), not part of the recourse.",
    "Split penalty: each source beyond the first opened for an order costs "
    "split_penalty (0 => splitting free; large => effectively all-or-nothing).",
    "Revenue per filled unit of an order-SKU = line_revenue / ordered_units; "
    "lost revenue = uncaptured revenue (the implicit lost-sale penalty), matching "
    "Nestle's Max(Revenue - Penalty - Shipping) with the percentage-cut penalty "
    "reduced to full lost-sale value when explicit penalty fields are absent.",
    "CVaR_alpha over S empirical scenarios: worst-case weights w in "
    "{0<=w_s<=1/(alpha S), sum w=1}; alpha=1 => expectation, alpha->0 => worst case.",
]


# ---------------------------------------------------------------------------
# 1. Instance assembly
# ---------------------------------------------------------------------------
@dataclass
class Instance:
    """A tractable, faithful divert instance for the robust layer."""
    orders: list                      # ordered LoadNumbers (focus orders in scope)
    skus: list                        # ordered SKU ids appearing in scope
    dcs: list                         # ordered DC ids appearing in scope
    # per (order, sku): nominal demand units, revenue per unit, cases-per-unit
    demand: dict                      # (o, sku) -> nominal ordered units
    rev_per_unit: dict                # (o, sku) -> revenue per unit
    units_per_case: dict              # (o, sku) -> units per case (for reporting)
    order_skus: dict                  # o -> list of skus
    default_dc: dict                  # o -> default DC
    shortlist: dict                   # o -> list of candidate DCs (default first)
    ship_cost: dict                   # (o, d) -> shipping cost per opened arc
    nominal_avail: dict               # (d, sku) -> nominal available units
    inv_series: dict                  # (d, sku) -> np.array of historical avail units
    zip_of: dict                      # o -> zip
    # index helpers
    var_index: dict = field(default_factory=dict)   # (o,d) -> binary index j
    var_list: list = field(default_factory=list)    # j -> (o,d)
    # precomputed recourse-LP arc structure (built once, independent of z/scenario)
    arcs: list = field(default_factory=list)        # a -> (o, d, sku)
    arc_rev: np.ndarray = None                      # a -> revenue per filled unit
    arc_bin: np.ndarray = None                      # a -> binary index j of (o,d)
    os_rows: list = field(default_factory=list)     # r -> (o, sku)      demand caps
    ds_rows: list = field(default_factory=list)     # r -> (d, sku)      inv caps
    arc_os: np.ndarray = None                       # a -> os-row index
    arc_ds: np.ndarray = None                       # a -> ds-row index

    @property
    def n_bin(self):
        return len(self.var_list)


def _fill_capability(g, dc, avail):
    """Nominal fraction of order-group g's demand (units) DC `dc` can fill."""
    dem = tot = 0.0
    for _, ln in g.iterrows():
        d = ln["ordered_units"]
        tot += d
        dem += min(d, avail.get((dc, ln["sku"]), 0.0))
    return dem / tot if tot else 0.0


def build_instance(orders: pd.DataFrame, cap: pd.DataFrame, ship: pd.DataFrame,
                   k_dc: int = 5, min_alt_fill: float = 0.30,
                   min_alts: int = 1, max_orders: int | None = 40,
                   nonfocus_priority: bool = True) -> Instance:
    """
    Assemble a divert instance: focus orders that have at least `min_alts`
    alternate DC(s) able to nominally fill >= `min_alt_fill` of the order, each
    with a shortlist of up to `k_dc` candidate DCs (default DC always included).
    Non-focus orders take inventory priority first (same basis as the scorecard).
    """
    orders = orders.copy()
    orders["is_focus_order"] = orders["LoadNumber"].isin(
        orders.loc[orders["IsInvAvail"].eq("N"), "LoadNumber"].unique())
    lines = dom_model.order_lines(orders)
    lines["ZipCode"] = pd.to_numeric(lines["ZipCode"], errors="coerce")

    focus_groups = {ld: g for ld, g in lines[lines.is_focus_order].groupby("LoadNumber")}
    nonfocus_groups = {ld: g for ld, g in lines[~lines.is_focus_order].groupby("LoadNumber")}

    ship_lu = dom_model.build_shipping_lookup(ship)
    cand_zip = dom_model.candidate_dcs_by_zip(ship)
    pool = dom_model.build_inventory_pool(cap)

    # non-focus orders consume inventory first
    if nonfocus_priority:
        dom_model.allocate_default(nonfocus_groups, pool, ship_lu)
    avail = dict(pool)

    # historical inventory series per (DC, SKU) for scenario sampling
    inv_series = _inventory_series(cap)

    # curate orders + shortlists
    order_ids, shortlist, default_dc, ship_cost, zip_of = [], {}, {}, {}, {}
    for ld, g in focus_groups.items():
        dc0 = int(g["default_dc"].iloc[0])
        zc = g["ZipCode"].iloc[0]
        if pd.isna(zc):
            continue
        zc = int(zc)
        cands = cand_zip.get(zc, set())
        # rank alternates by nominal fill capability, keep feasible ones
        alt_scored = []
        for d in cands:
            if d == dc0:
                continue
            if (zc, d) not in ship_lu:
                continue
            f = _fill_capability(g, d, avail)
            if f >= min_alt_fill:
                alt_scored.append((f, d))
        alt_scored.sort(reverse=True)
        alts = [d for _, d in alt_scored[: k_dc - 1]]
        if len(alts) < min_alts:
            continue
        sl = [dc0] + alts
        order_ids.append(ld)
        shortlist[ld] = sl
        default_dc[ld] = dc0
        zip_of[ld] = zc
        for d in sl:
            ship_cost[(ld, d)] = float(ship_lu.get((zc, d), np.nan))

    # keep the highest-revenue orders if capped
    if max_orders is not None and len(order_ids) > max_orders:
        rev = {ld: focus_groups[ld]["line_revenue"].sum() for ld in order_ids}
        order_ids = sorted(order_ids, key=lambda o: rev[o], reverse=True)[:max_orders]
        shortlist = {o: shortlist[o] for o in order_ids}
        default_dc = {o: default_dc[o] for o in order_ids}
        zip_of = {o: zip_of[o] for o in order_ids}

    # per (order, sku) demand + revenue
    demand, rev_per_unit, upc, order_skus = {}, {}, {}, {}
    sku_set, dc_set = set(), set()
    for ld in order_ids:
        g = focus_groups[ld]
        sks = []
        for _, ln in g.iterrows():
            sku = ln["sku"]
            du = float(ln["ordered_units"])
            if du <= 0:
                continue
            demand[(ld, sku)] = du
            rev_per_unit[(ld, sku)] = float(ln["line_revenue"]) / du if du else 0.0
            upc[(ld, sku)] = float(ln["units_per_case"] or 1.0)
            sks.append(sku)
            sku_set.add(sku)
        order_skus[ld] = sks
        for d in shortlist[ld]:
            dc_set.add(d)

    nominal_avail = {(d, s): avail.get((d, s), 0.0)
                     for d in dc_set for s in sku_set if (d, s) in avail}

    inst = Instance(
        orders=order_ids, skus=sorted(sku_set), dcs=sorted(dc_set),
        demand=demand, rev_per_unit=rev_per_unit, units_per_case=upc,
        order_skus=order_skus, default_dc=default_dc, shortlist=shortlist,
        ship_cost=ship_cost, nominal_avail=nominal_avail, inv_series=inv_series,
        zip_of=zip_of,
    )
    # binary variable index
    for ld in order_ids:
        for d in shortlist[ld]:
            inst.var_index[(ld, d)] = len(inst.var_list)
            inst.var_list.append((ld, d))
    _build_arc_structure(inst)
    return inst


def _build_arc_structure(inst: "Instance") -> None:
    """Precompute the static recourse-LP arcs and constraint-row maps (once)."""
    os_index, ds_index = {}, {}
    arcs, arc_rev, arc_bin, arc_os, arc_ds = [], [], [], [], []
    for o in inst.orders:
        for sku in inst.order_skus[o]:
            for d in inst.shortlist[o]:
                if (d, sku) not in inst.nominal_avail:
                    continue                      # DC does not carry this SKU
                os_key, ds_key = (o, sku), (d, sku)
                if os_key not in os_index:
                    os_index[os_key] = len(inst.os_rows); inst.os_rows.append(os_key)
                if ds_key not in ds_index:
                    ds_index[ds_key] = len(inst.ds_rows); inst.ds_rows.append(ds_key)
                arcs.append((o, d, sku))
                arc_rev.append(inst.rev_per_unit[(o, sku)])
                arc_bin.append(inst.var_index[(o, d)])
                arc_os.append(os_index[os_key])
                arc_ds.append(ds_index[ds_key])
    inst.arcs = arcs
    inst.arc_rev = np.array(arc_rev)
    inst.arc_bin = np.array(arc_bin, dtype=int)
    inst.arc_os = np.array(arc_os, dtype=int)
    inst.arc_ds = np.array(arc_ds, dtype=int)


def _inventory_series(cap: pd.DataFrame) -> dict:
    """(DC, SKU) -> np.array of Available_inventory across the horizon (>0 mean)."""
    c = cap[["LocationID", "MaterialID", "Available_inventory"]].copy()
    c["Available_inventory"] = pd.to_numeric(c["Available_inventory"], errors="coerce").fillna(0.0)
    out = {}
    for (d, s), grp in c.groupby(["LocationID", "MaterialID"]):
        arr = grp["Available_inventory"].to_numpy(dtype=float)
        if arr.size:
            out[(int(d), s)] = arr
    return out


# ---------------------------------------------------------------------------
# 2. Scenario generation  (joint inventory-level + demand + record-accuracy)
# ---------------------------------------------------------------------------
def make_scenarios(inst: Instance, S: int = 50, seed: int = 0,
                   demand_cv: float = 0.20, accuracy_cv: float = 0.10,
                   inv_from_history: bool = True, inv_scale: float = 1.0,
                   demand_scale: float = 1.0) -> list[dict]:
    """
    Build S empirical scenarios.  Each scenario is
        {'avail': {(d,sku): units}, 'demand': {(o,sku): units},
         'total_revenue': float}.
    Inventory levels are bootstrapped from the historical per-(DC,SKU) series
    (falling back to a lognormal around the nominal peak); a record-accuracy
    haircut multiplies them; demand is perturbed by lognormal noise.  `inv_scale`
    and `demand_scale` apply a deterministic drift/shock (used by the rolling
    R-QC-DRO simulation to encode regime changes).
    """
    rng = np.random.default_rng(seed)
    scen = []
    for _ in range(S):
        avail = {}
        for (d, s), nom in inst.nominal_avail.items():
            series = inst.inv_series.get((d, s))
            if inv_from_history and series is not None and series.size:
                lvl = float(rng.choice(series))
            else:
                lvl = float(nom) * float(np.exp(rng.normal(-0.5 * 0.3**2, 0.3)))
            acc = float(np.exp(rng.normal(-0.5 * accuracy_cv**2, accuracy_cv)))
            avail[(d, s)] = max(0.0, lvl * acc * inv_scale)
        demand, tot_rev = {}, 0.0
        for (o, s), d0 in inst.demand.items():
            mult = float(np.exp(rng.normal(-0.5 * demand_cv**2, demand_cv)))
            du = d0 * mult * demand_scale
            demand[(o, s)] = du
            tot_rev += inst.rev_per_unit[(o, s)] * du
        scen.append({"avail": avail, "demand": demand, "total_revenue": tot_rev})
    return scen


def nominal_scenario(inst: Instance) -> dict:
    """The single deterministic forecast (nominal inventory + ordered demand)."""
    tot_rev = sum(inst.rev_per_unit[k] * v for k, v in inst.demand.items())
    return {"avail": dict(inst.nominal_avail), "demand": dict(inst.demand),
            "total_revenue": tot_rev}


# ---------------------------------------------------------------------------
# 3. Recourse LP  L_s(z)  and cost / net-value
# ---------------------------------------------------------------------------
def recourse(inst: Instance, z: np.ndarray, scenario: dict) -> dict:
    """
    Maximise captured revenue for a fixed binary pattern z under `scenario` by
    solving one combined transportation LP over the open arcs.  Returns captured
    revenue, lost revenue, and per-order filled units.  Shipping/split are
    first-stage (functions of z only) and excluded here.
    """
    avail, demand = scenario["avail"], scenario["demand"]
    open_mask = z[inst.arc_bin] > 0.5             # which arcs are usable under z
    a_idx = np.nonzero(open_mask)[0]
    if a_idx.size == 0:
        total_rev = scenario["total_revenue"]
        return {"captured": 0.0, "lost": total_rev, "total_revenue": total_rev,
                "order_filled": {o: 0.0 for o in inst.orders}}

    n = a_idx.size
    c = -inst.arc_rev[a_idx]                       # maximise revenue

    # only constraint rows touched by open arcs
    os_used = np.unique(inst.arc_os[a_idx])
    ds_used = np.unique(inst.arc_ds[a_idx])
    os_pos = {r: i for i, r in enumerate(os_used)}
    ds_pos = {r: i for i, r in enumerate(ds_used)}
    n_os, n_ds = len(os_used), len(ds_used)

    rows, cols, data = [], [], []
    b = np.empty(n_os + n_ds)
    for i, a in enumerate(a_idx):
        rows.append(os_pos[inst.arc_os[a]]); cols.append(i); data.append(1.0)
        rows.append(n_os + ds_pos[inst.arc_ds[a]]); cols.append(i); data.append(1.0)
    for r in os_used:
        o, sku = inst.os_rows[r]
        b[os_pos[r]] = demand.get((o, sku), 0.0)
    for r in ds_used:
        d, sku = inst.ds_rows[r]
        b[n_os + ds_pos[r]] = avail.get((d, sku), 0.0)

    A = csr_matrix((data, (rows, cols)), shape=(n_os + n_ds, n))
    res = linprog(c, A_ub=A, b_ub=b, bounds=(0, None), method="highs")
    total_rev = scenario["total_revenue"]
    if not res.success:
        return {"captured": 0.0, "lost": total_rev, "total_revenue": total_rev,
                "order_filled": {o: 0.0 for o in inst.orders}}

    x = res.x
    captured = float(-res.fun)
    order_filled = {o: 0.0 for o in inst.orders}
    used_od = set()
    for i, a in enumerate(a_idx):
        o, d, _sku = inst.arcs[a]
        order_filled[o] += x[i]
        if x[i] > 1e-6:
            used_od.add((o, d))
    lost = total_rev - captured
    return {"captured": captured, "lost": lost, "total_revenue": total_rev,
            "order_filled": order_filled, "used_od": used_od}


def first_stage_cost(inst: Instance, z: np.ndarray, split_penalty: float = 0.0) -> dict:
    """Shipping + split penalty as a function of z only."""
    ship = 0.0
    for (o, d), j in inst.var_index.items():
        if z[j] > 0.5:
            c = inst.ship_cost.get((o, d), np.nan)
            if not np.isnan(c):
                ship += c
    n_sources = {o: 0 for o in inst.orders}
    for (o, d), j in inst.var_index.items():
        if z[j] > 0.5:
            n_sources[o] += 1
    extra = sum(max(0, n - 1) for n in n_sources.values())
    return {"shipping": ship, "split_penalty": split_penalty * extra,
            "n_sources": n_sources}


def cost(inst: Instance, z: np.ndarray, scenario: dict,
         split_penalty: float = 0.0) -> float:
    """Total cost = shipping(z) + split_penalty(z) + lost_revenue_s(z)."""
    fs = first_stage_cost(inst, z, split_penalty)
    rc = recourse(inst, z, scenario)
    return fs["shipping"] + fs["split_penalty"] + rc["lost"]


def net_value(inst: Instance, z: np.ndarray, scenario: dict,
              split_penalty: float = 0.0) -> float:
    """Captured revenue - shipping - split penalty (comparable to the scorecard)."""
    fs = first_stage_cost(inst, z, split_penalty)
    rc = recourse(inst, z, scenario)
    return rc["captured"] - fs["shipping"] - fs["split_penalty"]


def losses(inst: Instance, z: np.ndarray, scenarios: list[dict],
           split_penalty: float = 0.0) -> np.ndarray:
    """Vector of per-scenario cost L_s(z)."""
    return np.array([cost(inst, z, s, split_penalty) for s in scenarios])


# ---------------------------------------------------------------------------
# 4. CVaR  (the robust objective F)
# ---------------------------------------------------------------------------
def cvar(loss: np.ndarray, alpha: float) -> float:
    """
    CVaR_alpha of a loss sample = mean of the worst alpha-fraction, i.e.
    max_w { sum w_s L_s : 0<=w_s<=1/(alpha S), sum w=1 }.  alpha=1 -> mean.
    """
    loss = np.asarray(loss, float)
    S = loss.size
    if alpha >= 1.0:
        return float(loss.mean())
    w = cvar_weights(loss, alpha)
    return float(w @ loss)


def cvar_weights(loss: np.ndarray, alpha: float) -> np.ndarray:
    """Worst-case scenario weights achieving CVaR_alpha (capped-simplex vertex)."""
    loss = np.asarray(loss, float)
    S = loss.size
    if alpha >= 1.0:
        return np.full(S, 1.0 / S)
    cap = 1.0 / (alpha * S)
    order = np.argsort(-loss)          # worst first
    w = np.zeros(S)
    remaining = 1.0
    for i in order:
        wi = min(cap, remaining)
        w[i] = wi
        remaining -= wi
        if remaining <= 1e-12:
            break
    return w


def robust_F(inst: Instance, z: np.ndarray, scenarios: list[dict],
             alpha: float, split_penalty: float = 0.0) -> float:
    """True robust objective F(z) = CVaR_alpha of cost — the guard's yardstick."""
    return cvar(losses(inst, z, scenarios, split_penalty), alpha)


# ---------------------------------------------------------------------------
# 5. Quadratic surrogate  L_hat_s(z) = z' Q_s z + c_s' z + d_s
#
# Interactions arise from exactly two mechanisms (design invariant):
#   * substitution — two DCs opened for the SAME order (diminishing returns / split)
#   * contention   — two orders drawing on the SAME DC (shared inventory)
# so the quadratic is sparse and its support is known a priori, not learned.
# Using z_j^2 = z_j, diagonal terms fold into the linear coefficient.
# ---------------------------------------------------------------------------
def interaction_pairs(inst: Instance, prune_contention: bool = True) -> list[tuple]:
    """
    Binary-index pairs that can interact, tagged by mechanism (design invariant:
    only two mechanisms create curvature in lost_s(z)).  Returns (j, k, kind) with
    kind in {'substitution','contention'}.

    With `prune_contention` (default), two orders at the same DC are kept as an
    interaction only if they share at least one SKU that DC carries — otherwise
    opening both at that DC creates no competition and the pair is spurious.  This
    is the a-priori sparsity the design relies on; it cuts the feature count from
    O(orders^2 per DC) to the genuinely contended pairs.
    """
    pairs = []
    # substitution: same order, two different DCs (kept in full — always real)
    for o in inst.orders:
        js = [inst.var_index[(o, d)] for d in inst.shortlist[o]]
        for a in range(len(js)):
            for b in range(a + 1, len(js)):
                pairs.append((js[a], js[b], "substitution"))
    # contention: same DC, two different orders sharing a carried SKU
    dc_carries = {d: {s for (dd, s) in inst.nominal_avail if dd == d and
                      inst.nominal_avail[(dd, s)] > 0} for d in inst.dcs}
    order_sku = {o: set(inst.order_skus[o]) for o in inst.orders}
    by_dc = {}
    for (o, d), j in inst.var_index.items():
        by_dc.setdefault(d, []).append((o, j))
    for d, lst in by_dc.items():
        carried = dc_carries.get(d, set())
        eff = {o: order_sku[o] & carried for o, _ in lst}
        for a in range(len(lst)):
            for b in range(a + 1, len(lst)):
                oa, ja = lst[a]; ob, jb = lst[b]
                if prune_contention and not (eff[oa] & eff[ob]):
                    continue                      # no shared carried SKU -> no contention
                pairs.append((min(ja, jb), max(ja, jb), "contention"))
    seen, out = set(), []
    for j, k, kind in pairs:
        key = (j, k)
        if key not in seen:
            seen.add(key); out.append((j, k, kind))
    return out


@dataclass
class Surrogate:
    """Per-scenario quadratics + shared feature support and fit diagnostics."""
    pairs: list                # (j,k,kind)
    const: np.ndarray          # [S]        d_s
    lin: np.ndarray            # [S, n_bin] c_s
    quad: np.ndarray           # [S, n_pairs] coefficient on z_j z_k
    r2: np.ndarray             # [S] in-sample R^2 per scenario
    n_bin: int

    def weighted_QC(self, w: np.ndarray):
        """Combine scenarios by weights w -> (Q dict, c vector, const)."""
        c = w @ self.lin                       # [n_bin]
        qcoef = w @ self.quad                  # [n_pairs]
        Q = {}
        for (j, k, _), q in zip(self.pairs, qcoef):
            if abs(q) > 1e-9:
                Q[(j, k)] = Q.get((j, k), 0.0) + float(q)
        return Q, c, float(w @ self.const)

    def predict(self, w: np.ndarray, Z: np.ndarray) -> np.ndarray:
        """Predict weighted surrogate cost for pattern rows Z [m, n_bin]."""
        Q, c, d = self.weighted_QC(w)
        val = Z @ c + d
        for (j, k), q in Q.items():
            val = val + q * Z[:, j] * Z[:, k]
        return val


def analytic_surrogate(inst: Instance, scenarios: list[dict],
                       split_penalty: float = 0.0) -> Surrogate:
    """
    Closed-form second-order surrogate of cost L_s(z) — no regression, no LP
    sampling.  Exact to second order in z; the >=3-way contention it cannot see
    is precisely what the guard's true-F check catches.

    captured_hat(z) = sum_j solo_j z_j  -  sum_{(j,k)} corr_jk z_j z_k
      solo_j            revenue if only arc j=(o,d) were open  (sum_sku r*min(dem,avail))
      corr contention   two orders at DC d competing for a shared carried SKU:
                        the lower-revenue order loses the overlapping units
      corr substitution two DCs for one order o: fill capped at demand -> the
                        excess double-count is removed
    cost_hat(z) = total_rev_s + sum_j (ship_j - solo_j) z_j + sum_jk corr_jk z_j z_k
    """
    S = len(scenarios)
    n = inst.n_bin
    pairs = interaction_pairs(inst, prune_contention=True)
    pair_pos = {(j, k): i for i, (j, k, _) in enumerate(pairs)}
    const = np.zeros(S); lin = np.zeros((S, n)); quad = np.zeros((S, len(pairs)))

    # precompute static maps
    arc_of = inst.var_index                      # (o,d) -> j
    order_of_j = {j: od[0] for od, j in arc_of.items()}
    dc_of_j = {j: od[1] for od, j in arc_of.items()}
    dc_carries = {d: {s for (dd, s) in inst.nominal_avail if dd == d} for d in inst.dcs}

    for s_i, sc in enumerate(scenarios):
        avail, demand = sc["avail"], sc["demand"]
        # split penalty = sp * (n_sources - 1) per served order
        #               = sp * sum_j z_j  -  sp * n_orders   (linear in z)
        const[s_i] = sc["total_revenue"] - split_penalty * len(inst.orders)
        # solo gains + shipping (+ split penalty) into linear
        solo = np.zeros(n)
        for (o, d), j in arc_of.items():
            g = 0.0
            for sku in inst.order_skus[o]:
                a = avail.get((d, sku))
                if a is None:
                    continue
                dem = demand.get((o, sku), 0.0)
                if dem <= 0:
                    continue
                g += inst.rev_per_unit[(o, sku)] * min(dem, a)
            solo[j] = g
            ship = inst.ship_cost.get((o, d), np.nan)
            lin[s_i, j] = (0.0 if np.isnan(ship) else ship) - g + split_penalty
        # contention corrections (same DC, sharing carried SKU)
        by_dc = {}
        for (o, d), j in arc_of.items():
            by_dc.setdefault(d, []).append((o, j))
        for d, lst in by_dc.items():
            carried = dc_carries.get(d, set())
            for a_i in range(len(lst)):
                for b_i in range(a_i + 1, len(lst)):
                    oa, ja = lst[a_i]; ob, jb = lst[b_i]
                    key = (min(ja, jb), max(ja, jb))
                    if key not in pair_pos:
                        continue
                    corr = 0.0
                    shared = (set(inst.order_skus[oa]) & set(inst.order_skus[ob]) & carried)
                    for sku in shared:
                        a = avail.get((d, sku), 0.0)
                        if a <= 0:
                            continue
                        da = min(demand.get((oa, sku), 0.0), a)
                        db = min(demand.get((ob, sku), 0.0), a)
                        ov = da + db - a
                        if ov > 0:
                            r = min(inst.rev_per_unit[(oa, sku)], inst.rev_per_unit[(ob, sku)])
                            corr += r * ov
                    if corr != 0.0:
                        quad[s_i, pair_pos[key]] += corr
        # substitution corrections (same order, two DCs; fill capped at demand)
        for o in inst.orders:
            ds = inst.shortlist[o]
            for a_i in range(len(ds)):
                for b_i in range(a_i + 1, len(ds)):
                    da_, db_ = ds[a_i], ds[b_i]
                    ja, jb = arc_of[(o, da_)], arc_of[(o, db_)]
                    key = (min(ja, jb), max(ja, jb))
                    if key not in pair_pos:
                        continue
                    corr = 0.0
                    for sku in inst.order_skus[o]:
                        dem = demand.get((o, sku), 0.0)
                        aa = avail.get((da_, sku)); ab = avail.get((db_, sku))
                        if aa is None or ab is None or dem <= 0:
                            continue
                        excess = min(dem, aa) + min(dem, ab) - dem
                        if excess > 0:
                            corr += inst.rev_per_unit[(o, sku)] * min(excess, min(dem, aa), min(dem, ab))
                    if corr != 0.0:
                        quad[s_i, pair_pos[key]] += corr

    r2 = np.full(S, np.nan)                       # analytic: no in-sample fit
    return Surrogate(pairs=pairs, const=const, lin=lin, quad=quad, r2=r2, n_bin=n)


def sample_patterns(inst: Instance, n: int, rng, center: np.ndarray = None,
                    radius: int = None, p_open: float = 0.5,
                    ensure_default: bool = True) -> np.ndarray:
    """
    Sample n binary patterns.  If (center, radius) given, sample within a Hamming
    ball of the center (local design for trust-region refits); otherwise sample
    each arc open w.p. p_open (global design for the fidelity study).  With
    ensure_default, each order keeps at least its default DC open.
    """
    Z = np.zeros((n, inst.n_bin))
    default_j = {o: inst.var_index[(o, inst.default_dc[o])] for o in inst.orders}
    for i in range(n):
        if center is not None and radius is not None:
            z = center.copy()
            flips = rng.choice(inst.n_bin, size=rng.integers(1, radius + 1),
                               replace=False)
            z[flips] = 1 - z[flips]
        else:
            z = (rng.random(inst.n_bin) < p_open).astype(float)
        if ensure_default:
            for o in inst.orders:
                # guarantee at least one open source per order (default)
                if not any(z[inst.var_index[(o, d)]] > 0.5 for d in inst.shortlist[o]):
                    z[default_j[o]] = 1.0
        Z[i] = z
    return Z


def _design_matrix(Z: np.ndarray, pairs: list) -> np.ndarray:
    """[m, 1 + n_bin + n_pairs] features: const, linear, pairwise products."""
    m, n_bin = Z.shape
    cols = [np.ones((m, 1)), Z]
    if pairs:
        P = np.empty((m, len(pairs)))
        for c, (j, k, _) in enumerate(pairs):
            P[:, c] = Z[:, j] * Z[:, k]
        cols.append(P)
    return np.hstack(cols)


def fit_surrogate(inst: Instance, scenarios: list[dict], Z: np.ndarray,
                  split_penalty: float = 0.0, ridge: float = 1.0,
                  pairs: list = None) -> Surrogate:
    """
    Ridge-fit a per-scenario quadratic to true costs on sampled patterns Z.
    All scenarios share one design matrix -> a single factorisation with S RHS.
    """
    if pairs is None:
        pairs = interaction_pairs(inst)
    m = Z.shape[0]
    X = _design_matrix(Z, pairs)                 # [m, F]
    F = X.shape[1]
    # true costs Y [m, S]
    S = len(scenarios)
    Y = np.empty((m, S))
    for i in range(m):
        z = Z[i]
        fs = first_stage_cost(inst, z, split_penalty)
        base = fs["shipping"] + fs["split_penalty"]
        for s_i, sc in enumerate(scenarios):
            Y[i, s_i] = base + recourse(inst, z, sc)["lost"]
    # ridge (don't penalise the intercept)
    R = ridge * np.eye(F); R[0, 0] = 0.0
    XtX = X.T @ X + R
    beta = np.linalg.solve(XtX, X.T @ Y)         # [F, S]
    pred = X @ beta                              # [m, S]
    ss_res = ((Y - pred) ** 2).sum(0)
    ss_tot = ((Y - Y.mean(0)) ** 2).sum(0) + 1e-9
    r2 = 1 - ss_res / ss_tot

    const = beta[0]
    lin = beta[1:1 + inst.n_bin].T               # [S, n_bin]
    quad = beta[1 + inst.n_bin:].T               # [S, n_pairs]
    return Surrogate(pairs=pairs, const=const, lin=lin, quad=quad, r2=r2,
                     n_bin=inst.n_bin)


def surrogate_fidelity(inst: Instance, scenarios: list[dict], surr: Surrogate,
                       alpha: float, n_test: int = 60, seed: int = 7,
                       split_penalty: float = 0.0) -> dict:
    """
    Out-of-sample fidelity: on fresh test patterns compare true vs surrogate
    per-scenario cost (R^2) and — what actually matters — the robust objective
    F = CVaR_alpha (mean abs error and rank correlation).
    """
    rng = np.random.default_rng(seed)
    Z = sample_patterns(inst, n_test, rng)
    w_dummy = np.full(len(scenarios), 1.0 / len(scenarios))
    true_cost = np.empty((n_test, len(scenarios)))
    for i in range(n_test):
        L = losses(inst, Z[i], scenarios, split_penalty)
        true_cost[i] = L
    # per-scenario OOS R^2 (pooled)
    pred_cost = np.empty_like(true_cost)
    Q, c, d = surr.weighted_QC(np.eye(len(scenarios))[0] * 0)   # placeholder
    for s_i in range(len(scenarios)):
        w = np.zeros(len(scenarios)); w[s_i] = 1.0
        pred_cost[:, s_i] = surr.predict(w, Z)
    ss_res = ((true_cost - pred_cost) ** 2).sum()
    ss_tot = ((true_cost - true_cost.mean()) ** 2).sum() + 1e-9
    pooled_r2 = 1 - ss_res / ss_tot
    # robust objective fidelity
    trueF = np.array([cvar(true_cost[i], alpha) for i in range(n_test)])
    predF = np.array([cvar(pred_cost[i], alpha) for i in range(n_test)])
    mae = float(np.mean(np.abs(trueF - predF)))
    denom = float(trueF.mean())
    # Spearman rank correlation (does the surrogate rank patterns correctly?)
    tr = np.argsort(np.argsort(trueF)); pr = np.argsort(np.argsort(predF))
    spearman = float(np.corrcoef(tr, pr)[0, 1])
    return {"pooled_oos_r2": float(pooled_r2), "F_mae": mae,
            "F_mae_pct": mae / denom if denom else np.nan,
            "F_spearman": spearman, "insample_r2_median": float(np.median(surr.r2))}


# ---------------------------------------------------------------------------
# 6. SOLVE — QUBO oracle (the only quantum call; classical fallbacks provided)
# ---------------------------------------------------------------------------
def project_capped_simplex(v: np.ndarray, cap: float) -> np.ndarray:
    """Euclidean projection of v onto {0<=w<=cap, sum w=1} (sort + waterfill)."""
    n = v.size
    if cap * n < 1.0 - 1e-12:
        raise ValueError("cap too small to sum to 1")
    # bisection on the shift tau: w = clip(v - tau, 0, cap), sum(w)=1
    lo, hi = (v - cap).min(), v.max()
    for _ in range(60):
        tau = 0.5 * (lo + hi)
        s = np.clip(v - tau, 0.0, cap).sum()
        if s > 1.0:
            lo = tau
        else:
            hi = tau
    return np.clip(v - 0.5 * (lo + hi), 0.0, cap)


def eg_reweight(w: np.ndarray, L: np.ndarray, alpha: float,
                eta: float = 1e-5) -> np.ndarray:
    """
    One exponentiated-gradient (mirror ascent) step on the scenario weights to
    maximise sum_s w_s L_s, then project onto the CVaR capped simplex.  Mirror
    descent (not exact best response) is what prevents saddle cycling.
    """
    S = L.size
    cap = 1.0 / (alpha * S) if alpha < 1 else 1.0 / S
    Ln = (L - L.mean()) / (L.std() + 1e-9)     # scale-free step
    w_new = w * np.exp(eta * Ln * S)
    w_new /= w_new.sum()
    return project_capped_simplex(w_new, cap)


def build_bqm(inst: Instance, Q: dict, c: np.ndarray, mode: str = "aon",
              incumbent: np.ndarray = None, trust_lambda: float = 0.0,
              card_penalty: float = None):
    """
    Build a dimod BQM to MINIMISE the (weighted) surrogate cost plus:
      * cardinality penalty  P*(sum_d z[o,d] - 1)^2   (mode 'aon', all-or-nothing)
        or a soft >=1 penalty (mode 'split'),
      * a linear trust-region penalty  trust_lambda * Hamming(z, incumbent).
    Returns (bqm, offset).
    """
    import dimod
    n = inst.n_bin
    lin = {j: float(c[j]) for j in range(n)}
    quad = {}
    for (j, k), q in Q.items():
        quad[(j, k)] = quad.get((j, k), 0.0) + float(q)

    scale = (abs(c).sum() + sum(abs(v) for v in Q.values())) / max(n, 1) + 1.0
    if card_penalty is None:
        card_penalty = 10.0 * scale
    offset = 0.0
    order_js = {o: [inst.var_index[(o, d)] for d in inst.shortlist[o]] for o in inst.orders}

    if mode == "aon":
        # P*(sum_j z_j - 1)^2 = P*[ sum_j z_j(1-1)*... ] expand:
        # (S-1)^2 with S=sum z: = sum_j z_j*(-1) + 2*sum_{j<k} z_j z_k + 1  (using z^2=z)
        for o, js in order_js.items():
            for j in js:
                lin[j] = lin.get(j, 0.0) + card_penalty * (-1.0)
            for a in range(len(js)):
                for b in range(a + 1, len(js)):
                    key = (min(js[a], js[b]), max(js[a], js[b]))
                    quad[key] = quad.get(key, 0.0) + 2.0 * card_penalty
            offset += card_penalty
    elif mode == "split":
        # soft >=1: penalise the empty pattern per order.  Encourage >=1 open by a
        # small linear reward; empties are already dominated by lost-sale cost.
        for o, js in order_js.items():
            for j in js:
                lin[j] = lin.get(j, 0.0) - 0.25 * scale

    if incumbent is not None and trust_lambda > 0:
        for j in range(n):
            # Hamming(z_j, inc_j) = z_j + inc_j - 2 z_j inc_j  (linear in z_j)
            inc = incumbent[j]
            lin[j] = lin.get(j, 0.0) + trust_lambda * (1.0 - 2.0 * inc)
            offset += trust_lambda * inc

    bqm = dimod.BinaryQuadraticModel(lin, quad, offset, dimod.BINARY)
    return bqm, offset


def solve_qubo(bqm, oracle: str = "neal", num_reads: int = 200, seed: int = 0,
               top_k: int = 8) -> list[np.ndarray]:
    """
    Sample the QUBO and return up to top_k distinct patterns (lowest energy first)
    as z-vectors.  oracle in {'neal' (simulated annealing), 'tabu', 'exact'}.
    The quantum QAOA path is `solve_qaoa` (small instances only).
    """
    n = bqm.num_variables
    var_order = sorted(bqm.variables)
    if oracle == "neal":
        import neal
        ss = neal.SimulatedAnnealingSampler().sample(bqm, num_reads=num_reads, seed=seed)
    elif oracle == "tabu":
        import tabu
        ss = tabu.TabuSampler().sample(bqm, num_reads=num_reads, seed=seed)
    elif oracle == "exact":
        import dimod
        ss = dimod.ExactSolver().sample(bqm)
    else:
        raise ValueError(oracle)
    out, seen = [], set()
    for rec in ss.aggregate().data(["sample", "energy"]):
        z = np.array([rec.sample[v] for v in var_order], float)
        key = tuple(z.astype(int))
        if key in seen:
            continue
        seen.add(key); out.append(z)
        if len(out) >= top_k:
            break
    return out


# ---------------------------------------------------------------------------
# 7. S-QC-DRO — the guarded mirror-descent + QUBO loop
# ---------------------------------------------------------------------------
def default_pattern(inst: Instance) -> np.ndarray:
    z = np.zeros(inst.n_bin)
    for o in inst.orders:
        z[inst.var_index[(o, inst.default_dc[o])]] = 1.0
    return z


def sqcdro(inst: Instance, scenarios: list[dict], alpha: float = 0.2,
           mode: str = "aon", split_penalty: float = 0.0,
           z0: np.ndarray = None, max_iter: int = 30, eta: float = 3e-4,
           oracle: str = "neal", num_reads: int = 250, top_k: int = 6,
           trust_frac: float = 0.6, tol: float = 1.0, seed: int = 0,
           surr: "Surrogate" = None, patience: int = 6,
           verbose: bool = True) -> dict:
    """
    Static S-QC-DRO with the analytic second-order surrogate.

    The surrogate is exact to second order *everywhere*, so it is built once; each
    iteration only (1) EVALUATEs the incumbent's per-scenario losses, (2) REWEIGHTs
    the CVaR scenario weights by one mirror-ascent step, (3) BUILDs the weighted
    QUBO with a trust-region pull to the incumbent, (4) SOLVEs it (the only oracle
    call), and (5) GUARDs — verifies the top candidates on *true* F and accepts
    only a strict improvement.  Hence F is monotone non-increasing across accepted
    steps and a bad quantum solve costs at most one wasted iteration.
    """
    rng = np.random.default_rng(seed)
    if surr is None:
        surr = analytic_surrogate(inst, scenarios, split_penalty)
    z = default_pattern(inst) if z0 is None else z0.copy()
    w = np.full(len(scenarios), 1.0 / len(scenarios))
    F_star = robust_F(inst, z, scenarios, alpha, split_penalty)
    history = [{"iter": 0, "F": F_star, "accepted": True, "n_open": int(z.sum())}]
    if verbose:
        print(f"[init] F(CVaR_{alpha}) = ${F_star:,.0f}  open={int(z.sum())}")

    stale = 0
    for it in range(1, max_iter + 1):
        L = losses(inst, z, scenarios, split_penalty)          # EVALUATE
        w = eg_reweight(w, L, alpha, eta)                      # REWEIGHT (mirror ascent)
        Q, c, _ = surr.weighted_QC(w)                         # BUILD
        tl = trust_frac * (np.abs(c).mean() + 1.0) * (1.0 + stale)   # tighten when stale
        bqm, _ = build_bqm(inst, Q, c, mode=mode, incumbent=z, trust_lambda=tl)
        cands = solve_qubo(bqm, oracle=oracle, num_reads=num_reads,
                          seed=int(rng.integers(1 << 30)), top_k=top_k)   # SOLVE
        if cands:                                             # GUARD
            svals = surr.predict(w, np.array(cands))
            cands = [cands[i] for i in np.argsort(svals)]
        best_z, best_F = None, F_star
        for zc in cands[:top_k]:
            Fz = robust_F(inst, zc, scenarios, alpha, split_penalty)
            if Fz < best_F - tol:
                best_z, best_F = zc, Fz
        accepted = best_z is not None
        if accepted:
            z, F_star = best_z, best_F; stale = 0
        else:
            stale += 1
        history.append({"iter": it, "F": F_star, "accepted": accepted,
                        "n_open": int(z.sum()), "stale": stale})
        if verbose:
            print(f"[{it:02d}] {'accept' if accepted else '  --  '} "
                  f"F=${F_star:,.0f}  open={int(z.sum())}")
        if stale >= patience:
            break
    return {"z": z, "F": F_star, "alpha": alpha, "history": history,
            "w": w, "mode": mode, "surr": surr}


def solve_nominal_milp(inst: Instance, scenario: dict, mode: str = "aon",
                       split_penalty: float = 0.0, time_limit: float = 30.0) -> dict:
    """
    Exact deterministic anchor on the SAME instance: choose the divert pattern z
    and fill x to maximise net value (captured revenue - shipping - split penalty)
    under a single (nominal) scenario, solved with OR-Tools/CBC.  This is the
    'MILP' comparator the robust plan is measured against on identical orders.
    """
    from ortools.linear_solver import pywraplp
    m = pywraplp.Solver.CreateSolver("CBC")
    avail, demand = scenario["avail"], scenario["demand"]
    z = {j: m.BoolVar(f"z{j}") for j in range(inst.n_bin)}
    # continuous fill per open arc
    x = {}
    for a, (o, d, sku) in enumerate(inst.arcs):
        x[a] = m.NumVar(0, demand.get((o, sku), 0.0), f"x{a}")
    # link fill to open arc: x_a <= z[(o,d)] * demand
    for a, (o, d, sku) in enumerate(inst.arcs):
        j = inst.var_index[(o, d)]
        m.Add(x[a] <= z[j] * demand.get((o, sku), 0.0))
    # order-sku demand caps
    from collections import defaultdict
    os_terms = defaultdict(list); ds_terms = defaultdict(list)
    for a, (o, d, sku) in enumerate(inst.arcs):
        os_terms[(o, sku)].append(x[a]); ds_terms[(d, sku)].append(x[a])
    for (o, sku), xs in os_terms.items():
        m.Add(sum(xs) <= demand.get((o, sku), 0.0))
    for (d, sku), xs in ds_terms.items():
        m.Add(sum(xs) <= avail.get((d, sku), 0.0))
    # cardinality
    for o in inst.orders:
        js = [inst.var_index[(o, dd)] for dd in inst.shortlist[o]]
        if mode == "aon":
            m.Add(sum(z[j] for j in js) == 1)
        else:
            m.Add(sum(z[j] for j in js) >= 1)
    # objective: revenue - shipping - split
    rev = sum(inst.arc_rev[a] * x[a] for a in range(len(inst.arcs)))
    ship = sum((0.0 if np.isnan(inst.ship_cost.get(inst.var_list[j], np.nan))
                else inst.ship_cost[inst.var_list[j]]) * z[j] for j in range(inst.n_bin))
    # split penalty: (n_sources - 1) per order, linearised via sum z - 1 (>=0 for aon/split)
    split_terms = []
    for o in inst.orders:
        js = [inst.var_index[(o, dd)] for dd in inst.shortlist[o]]
        split_terms.append(sum(z[j] for j in js) - 1)
    m.Maximize(rev - ship - split_penalty * sum(split_terms))
    m.SetTimeLimit(int(time_limit * 1000))
    status = m.Solve()
    zsol = np.array([z[j].solution_value() for j in range(inst.n_bin)])
    return {"z": (zsol > 0.5).astype(float), "net_value": m.Objective().Value(),
            "status": status}


def solve_robust_milp(inst: Instance, scenarios: list[dict], alpha: float,
                      mode: str = "aon", split_penalty: float = 0.0,
                      time_limit: float = 120.0, verbose: bool = False) -> dict:
    """
    Exact two-stage CVaR MILP (the fair robust competitor to S-QC-DRO).

    Minimise CVaR_alpha of cost over the belief `scenarios` with first-stage
    binaries z and per-scenario recourse x, via the Rockafellar-Uryasev
    epigraph:  CVaR = min_eta  eta + (1/(alpha S)) sum_s u_s,  u_s >= cost_s - eta.
    Solved with OR-Tools/CBC.  Returns the plan z, the CVaR value, solve time and
    status; if CBC cannot close it within `time_limit` the incumbent (or "no
    solution") is returned — an intractability that is itself informative.
    """
    from ortools.linear_solver import pywraplp
    from collections import defaultdict
    m = pywraplp.Solver.CreateSolver("CBC")
    S = len(scenarios)
    INF = m.infinity()

    z = {j: m.BoolVar(f"z{j}") for j in range(inst.n_bin)}
    eta = m.NumVar(-INF, INF, "eta")
    u = {s: m.NumVar(0, INF, f"u{s}") for s in range(S)}

    # cardinality
    for o in inst.orders:
        js = [inst.var_index[(o, d)] for d in inst.shortlist[o]]
        if mode == "aon":
            m.Add(sum(z[j] for j in js) == 1)
        else:
            m.Add(sum(z[j] for j in js) >= 1)

    ship_lin = m.Sum((0.0 if np.isnan(inst.ship_cost.get(inst.var_list[j], np.nan))
                      else inst.ship_cost[inst.var_list[j]]) * z[j] for j in range(inst.n_bin))
    split_lin = m.Sum(z[j] for j in range(inst.n_bin)) - len(inst.orders)

    for s, sc in enumerate(scenarios):
        avail, demand = sc["avail"], sc["demand"]
        x = {}
        os_terms, ds_terms = defaultdict(list), defaultdict(list)
        rev_expr = []
        for a, (o, d, sku) in enumerate(inst.arcs):
            dem = demand.get((o, sku), 0.0)
            xa = m.NumVar(0, dem, f"x{s}_{a}")
            x[a] = xa
            m.Add(xa <= z[inst.var_index[(o, d)]] * dem)      # gated by open arc
            os_terms[(o, sku)].append(xa); ds_terms[(d, sku)].append(xa)
            rev_expr.append(inst.arc_rev[a] * xa)
        for (o, sku), xs in os_terms.items():
            m.Add(sum(xs) <= demand.get((o, sku), 0.0))
        for (d, sku), xs in ds_terms.items():
            m.Add(sum(xs) <= avail.get((d, sku), 0.0))
        captured = m.Sum(rev_expr)
        cost_s = ship_lin + split_penalty * split_lin + (sc["total_revenue"] - captured)
        m.Add(u[s] >= cost_s - eta)

    m.Minimize(eta + (1.0 / (alpha * S)) * m.Sum(u[s] for s in range(S)))
    m.SetTimeLimit(int(time_limit * 1000))
    import time
    t0 = time.time()
    status = m.Solve()
    solve_t = time.time() - t0
    STAT = {pywraplp.Solver.OPTIMAL: "OPTIMAL", pywraplp.Solver.FEASIBLE: "FEASIBLE",
            pywraplp.Solver.INFEASIBLE: "INFEASIBLE", pywraplp.Solver.NOT_SOLVED: "NOT_SOLVED"}
    ok = status in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE)
    zsol = np.array([z[j].solution_value() for j in range(inst.n_bin)]) if ok else None
    return {"z": (zsol > 0.5).astype(float) if ok else None,
            "cvar": m.Objective().Value() if ok else None,
            "status": STAT.get(status, str(status)), "solve_time": solve_t,
            "n_x_vars": S * len(inst.arcs)}


def plan_kpis(inst: Instance, z: np.ndarray, scenarios: list[dict], alpha: float,
              split_penalty: float = 0.0) -> dict:
    """
    The four decision KPIs for a plan, averaged over `scenarios` (use a held-out
    world for out-of-sample numbers).  Cost, CVaR and shipping all use the SAME
    first-stage (per-opened-arc) shipping model the methods actually optimise, so
    the reported KPIs are consistent with the objective.  `used_shipping` (only
    arcs that carry flow) is reported alongside as the realistic operational value;
    for all-or-nothing plans the two coincide except for orders that fill nothing.
    """
    fs = first_stage_cost(inst, z, split_penalty)
    ship_open = fs["shipping"] + fs["split_penalty"]
    fills, costs, used = [], [], []
    for sc in scenarios:
        rc = recourse(inst, z, sc)
        ordered = sum(sc["demand"].get((o, s), 0.0)
                      for o in inst.orders for s in inst.order_skus[o])
        fills.append(sum(rc["order_filled"].values()) / ordered if ordered else 0.0)
        costs.append(ship_open + rc["lost"])                 # == cost()/losses()
        us = 0.0
        for (o, d) in rc.get("used_od", ()):
            c = inst.ship_cost.get((o, d), np.nan)
            us += 0.0 if np.isnan(c) else c
        used.append(us)
    costs = np.array(costs)
    return {"fill_rate": float(np.mean(fills)), "shipping": float(fs["shipping"]),
            "used_shipping": float(np.mean(used)),
            "mean_cost": float(costs.mean()), "cvar_cost": float(cvar(costs, alpha))}


def local_search_polish(inst: Instance, z: np.ndarray, scenarios: list[dict],
                        alpha: float, split_penalty: float = 0.0, max_passes: int = 5,
                        tol: float = 1.0, verbose: bool = False) -> tuple:
    """
    Coordinate descent on the TRUE robust objective (all-or-nothing).  For each
    order, try every candidate DC and keep the single-source reassignment that most
    reduces the true CVaR of cost; repeat until a full pass makes no improvement.
    Because it scores the exact objective it has no surrogate bias — it fixes the
    S-QC-DRO loop's habit of stalling at a surrogate-induced local minimum.
    """
    z = z.copy()
    F = robust_F(inst, z, scenarios, alpha, split_penalty)
    for p in range(max_passes):
        improved = False
        for o in inst.orders:
            js = [inst.var_index[(o, d)] for d in inst.shortlist[o]]
            best_j, best_F = None, F
            for j in js:
                zt = z.copy()
                for k in js:
                    zt[k] = 0.0
                zt[j] = 1.0
                Ft = robust_F(inst, zt, scenarios, alpha, split_penalty)
                if Ft < best_F - tol:
                    best_j, best_F = j, Ft
            if best_j is not None:
                for k in js:
                    z[k] = 0.0
                z[best_j] = 1.0
                F = best_F
                improved = True
        if verbose:
            print(f"  polish pass {p}: F=${F:,.0f}")
        if not improved:
            break
    return z, F


def stress_augment(inst: Instance, scenarios: list[dict], extra: int = 0,
                   inv_haircut: float = 0.85, seed: int = 0) -> list[dict]:
    """
    Wasserstein-style ambiguity widening: append `extra` stressed copies of the
    empirical scenarios (inventory scaled by inv_haircut, sampled), so the CVaR
    objective hedges against distributions worse than the empirical one — a cheap,
    finite-support proxy for a Wasserstein ball that improves out-of-sample
    robustness without changing the qubit count.
    """
    if extra <= 0:
        return scenarios
    rng = np.random.default_rng(seed)
    aug = list(scenarios)
    for _ in range(extra):
        base = scenarios[int(rng.integers(len(scenarios)))]
        avail = {k: v * inv_haircut for k, v in base["avail"].items()}
        aug.append({"avail": avail, "demand": dict(base["demand"]),
                    "total_revenue": base["total_revenue"]})
    return aug


def calibrate_ambiguity(inst: Instance, belief: list[dict], alpha: float,
                        radii=(0.0, 0.08, 0.15, 0.25), split_penalty: float = 0.0,
                        val_frac: float = 0.4, seed: int = 0) -> float:
    """
    Data-driven Wasserstein ambiguity-radius selection (Mohajerin Esfahani & Kuhn,
    arXiv:1505.05116).  Split the belief set into train/validation; for each candidate
    radius, fit a plan on the stress-widened train set and score its CVaR on the
    held-out validation set; return the radius with the best *validation* CVaR.  This
    is what turns the ambiguity set from an overfitting knob into a generalization one.
    """
    rng = np.random.default_rng(seed)
    n = len(belief)
    idx = rng.permutation(n)
    nv = max(2, int(val_frac * n))
    val = [belief[i] for i in idx[:nv]]
    train = [belief[i] for i in idx[nv:]]
    best_r, best_v = radii[0], np.inf
    for r in radii:
        fit = stress_augment(inst, train, extra=max(1, int(0.5 * len(train))),
                             inv_haircut=1.0 - r, seed=seed)
        z, _ = local_search_polish(inst, default_pattern(inst), fit, alpha,
                                   split_penalty, max_passes=3)
        v = robust_F(inst, z, val, alpha, split_penalty)
        if v < best_v:
            best_v, best_r = v, r
    return best_r


def robust_solve(inst: Instance, belief: list[dict], alpha: float, radius: float,
                 split_penalty: float = 0.0, quantum: bool = True, num_reads: int = 400,
                 max_iter: int = 25, warm_passes: int = 5, refine_passes: int = 3,
                 seed: int = 0, verbose: bool = False) -> dict:
    """
    Improved quantum-classical DRO pipeline (WS-QC-DRO), literature-grounded:

      1. Wasserstein stress-augment the belief set (radius from `calibrate_ambiguity`)
         -> generalization (Esfahani & Kuhn).
      2. Classical local-search warm start on the true CVaR -> a strong incumbent.
      3. WARM-STARTED QUBO refinement (Egger et al., arXiv:2009.10095): the guarded
         S-QC-DRO loop is seeded at the warm incumbent, so — because the guard accepts
         only true-CVaR improvements — the result is provably >= the classical plan and
         can only improve it.  The guard's top-k true-CVaR screen is exactly the CVaR
         sample-aggregation of Barkoutsos et al. (arXiv:1907.04769).
      4. Final polish.

    `quantum=False` returns the pure classical-DRO plan (warm start only), for ablation.
    Returns the plan and the components' true CVaR for transparency.
    """
    fit = stress_augment(inst, belief, extra=max(1, int(0.5 * len(belief))),
                         inv_haircut=1.0 - radius, seed=seed)
    z_warm, F_warm = local_search_polish(inst, default_pattern(inst), fit, alpha,
                                         split_penalty, max_passes=warm_passes)
    if not quantum:
        return {"z": z_warm, "F_warm": F_warm, "F": F_warm, "quantum": False}
    surr = analytic_surrogate(inst, fit, split_penalty)
    sol = sqcdro(inst, fit, alpha=alpha, mode="aon", z0=z_warm, split_penalty=split_penalty,
                 max_iter=max_iter, num_reads=num_reads, seed=seed, surr=surr, verbose=verbose)
    z, F_ref = local_search_polish(inst, sol["z"], fit, alpha, split_penalty, max_passes=refine_passes)
    if F_ref > F_warm:                      # warm-start safety: never worse than classical
        z, F_ref = z_warm, F_warm
    return {"z": z, "F_warm": F_warm, "F_qubo": sol["F"], "F": F_ref, "quantum": True,
            "improved_on_warm": F_ref < F_warm - 1.0}


def evaluate_plan(inst: Instance, z: np.ndarray, scenarios: list[dict],
                  alpha_levels=(1.0, 0.5, 0.2, 0.1), split_penalty: float = 0.0,
                  nominal: dict = None) -> dict:
    """Score a pattern: nominal net value + cost CVaR at several alpha levels."""
    L = losses(inst, z, scenarios, split_penalty)
    out = {"n_open": int(z.sum()),
           "n_diverts": int(sum(1 for o in inst.orders
                                if z[inst.var_index[(o, inst.default_dc[o])]] < 0.5
                                or z.sum() and any(
                                    z[inst.var_index[(o, d)]] > 0.5
                                    for d in inst.shortlist[o] if d != inst.default_dc[o])))}
    for a in alpha_levels:
        out[f"cost_cvar_{a}"] = cvar(L, a)
        out[f"netval_worst_{a}"] = None
    # worst-case net value = total_rev - cost on the CVaR-active scenarios
    for a in alpha_levels:
        wts = cvar_weights(L, a)
        active = wts > 1e-12
        tot_rev = np.array([s["total_revenue"] for s in scenarios])
        nv = tot_rev - L
        out[f"netval_worst_{a}"] = float((wts * nv).sum())
    if nominal is not None:
        out["netval_nominal"] = float(net_value(inst, z, nominal, split_penalty))
    out["cost_mean"] = float(L.mean())
    out["cost_worst"] = float(L.max())
    return out


# ---------------------------------------------------------------------------
# 8. Quantum path — QAOA on a tractable sub-instance (the device interface)
# ---------------------------------------------------------------------------
def solve_qaoa_subset(inst: Instance, Q: dict, c: np.ndarray, order_subset: list,
                      mode: str = "aon", reps: int = 2, maxiter: int = 80,
                      seed: int = 0) -> dict:
    """
    Solve the surrogate QUBO restricted to `order_subset` (few binaries) with
    QAOA on a statevector simulator, cross-checked against the exact ground state
    and OR-Tools — the same faithfulness check as NB04, now inside the DRO loop.
    Demonstrates the quantum interface; the full loop uses the classical oracle.
    """
    from qiskit_optimization import QuadraticProgram
    from qiskit_optimization.converters import QuadraticProgramToQubo
    from qiskit_optimization.algorithms import MinimumEigenOptimizer
    from qiskit_algorithms import QAOA, NumPyMinimumEigensolver
    from qiskit_algorithms.optimizers import COBYLA
    from qiskit.primitives import StatevectorSampler

    js = [inst.var_index[(o, d)] for o in order_subset for d in inst.shortlist[o]]
    jset = set(js)
    local = {j: i for i, j in enumerate(js)}
    qp = QuadraticProgram("dom_dro_subset")
    for j in js:
        qp.binary_var(f"x{local[j]}")
    lin = {f"x{local[j]}": float(c[j]) for j in js}
    quad = {}
    for (a, b), q in Q.items():
        if a in jset and b in jset:
            quad[(f"x{local[a]}", f"x{local[b]}")] = float(q)
    qp.minimize(linear=lin, quadratic=quad)
    if mode == "aon":
        for o in order_subset:
            members = {f"x{local[inst.var_index[(o, d)]]}": 1 for d in inst.shortlist[o]}
            qp.linear_constraint(members, "==", 1, name=f"aon_{o}")

    qubo = QuadraticProgramToQubo().convert(qp)
    n_qubits = qubo.get_num_vars()
    import time
    res = {"n_qubits": n_qubits, "n_bin": len(js)}
    t = time.time()
    exact = MinimumEigenOptimizer(NumPyMinimumEigensolver()).solve(qp)
    res["exact_obj"] = float(exact.fval); res["exact_time"] = time.time() - t
    t = time.time()
    qaoa = QAOA(sampler=StatevectorSampler(), optimizer=COBYLA(maxiter=maxiter), reps=reps)
    qres = MinimumEigenOptimizer(qaoa).solve(qp)
    res["qaoa_obj"] = float(qres.fval); res["qaoa_time"] = time.time() - t
    res["qaoa_matches_exact"] = abs(res["qaoa_obj"] - res["exact_obj"]) < 1.0
    return res

