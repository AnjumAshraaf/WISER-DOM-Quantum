# Quantum & Robust Optimization for Distributed Order Management (DOM)

**WISER × Nestlé Global Quantum + AI Challenge 2026 — final submission**

Distributed Order Management decides how to **divert** customer orders across distribution
centers (DCs) when the default DC cannot fill them. We solve the anonymized Nestlé data pack with
**five methods on one common instance**, then score every plan **out-of-sample** on **two worlds**
using the **same four KPIs** — so the two cases compare the identical methods side by side:

| Case | Realised world | What it shows |
|---|---|---|
| **1 — Normal** | inventory & demand match the forecast (calm) | the *price* of robustness |
| **2 — Disruption** | inventory ×0.62, demand ×1.12 (shortfall + surge) | the *value* of robustness |

**The five methods** (all trained on the *same* belief sample — a fair SAA-vs-DRO comparison):

| Method | Type | Fits |
|---|---|---|
| Greedy | heuristic, non-robust | expected cost (myopic) |
| MILP (nominal) | exact, non-robust | expected cost (SAA/EVP) |
| Quantum-classical (nominal) | QUBO/QAOA-refined, non-robust | expected cost |
| DRO (exact CVaR-MILP) | classical, **robust** | CVaR of cost |
| WS-DRO (quantum-classical) | Wasserstein CVaR-DRO + QUBO/QAOA refiner, **robust** | CVaR + Wasserstein ball |

**Common instance:** the 20 highest-revenue focus orders from the Nestlé data (100 binaries) —
the largest size at which the *exact* CVaR-DRO is tractable, so all five methods can be compared
head-to-head. KPIs are per-plan, out-of-sample, averaged over 3 seeds:
robustness = worst-case cost (**CVaR** of cost), **mean cost**, **fill rate** (COF), **shipping**.

```bash
python run_compare.py     # fits all 5 methods once, scores both worlds, writes results/ + both figures (~10 min)
python make_figures.py    # (optional) rebuild both figures from existing results/
```

---

## Case 1 — Normal world (calm)

Realised inventory and demand match the forecast (with normal sampling noise).

| Method | Robustness (CVaR) | Mean cost | Fill | Shipping | Fit |
|---|---:|---:|---:|---:|---:|
| Greedy | $562k ±11k | $483k | 92.8% | $38.1k | 0 s |
| MILP (nominal) | $543k ±24k | $471k | 93.0% | $39.7k | 3 s |
| Quantum-classical (nominal) | $560k ±25k | $483k | 92.8% | $38.0k | 5 s |
| DRO (exact CVaR-MILP) | $524k ±14k | $453k | 93.4% | $49.3k | 195 s |
| WS-DRO (quantum-classical) | $547k ±10k | $464k | 93.1% | $42.6k | 64 s |

- When nothing goes wrong the **five methods are a statistical tie on cost, worst-case cost and
  fill** (differences sit inside the seed spread). They separate on **shipping**: the robust plans
  divert more, spending **~20–30% more on shipping** ($42–49k vs $38–40k).
- That extra shipping is the **price of robustness** — and in the calm world it buys little you can
  measure. The non-robust MILP is the leanest sensible choice here.

## Case 2 — Disruption / failure / high demand

The same five plans, now scored on a disrupted world (inventory ×0.62, demand ×1.12).

| Method | Robustness (CVaR) | Mean cost | Fill | Shipping | Fit |
|---|---:|---:|---:|---:|---:|
| Greedy | $764k ±22k | $663k | 91.6% | $38.1k | 0 s |
| MILP (nominal) | $764k ±27k | $658k | 91.7% | $39.7k | 3 s |
| Quantum-classical (nominal) | $758k ±19k | $658k | 91.6% | $38.0k | 5 s |
| DRO (exact CVaR-MILP) | $727k ±20k | $630k | 92.1% | $49.3k | 195 s |
| **WS-DRO (quantum-classical)** | **$724k ±16k** | **$628k** | 91.9% | **$42.6k** | 64 s |

- Now the hedging **pays off**: the robust plans' worst-case cost and mean cost drop **~5% below**
  the non-robust plans, and fill holds up. Measured as **degradation from calm to disruption**,
  **WS-DRO is the most resilient** (+32% CVaR) vs the non-robust plans (+35–41%).
- Among the robust methods, the **quantum-classical WS-DRO matches the exact DRO's robustness
  ($724k vs $727k, tighter spread) at ~14% less shipping and ~3× the speed** (64 s vs 195 s), and it
  keeps running where the exact CVaR-MILP becomes intractable at larger sizes.

## Nestlé-scorecard KPIs (both cases, reporting only)

The four cost/robustness KPIs above are the optimization objective. Nestlé's own output file
(`Output_order_level_data.csv`) tracks more, so we also **report** four scorecard KPIs — computed
directly from each plan, **without changing the optimization** (`figures/case1_nestle.png`,
`figures/case2_nestle.png`): **COF increase** (`COF_Increase`), **net saving vs do-nothing**
(`Net_Cost/Saving`), **fill-penalty exposure** (`Additional_Fines`, a proxy from each order's
`FillRateThreshold` + `FixedPenalty`), and **average ship distance** (`DivertedDCDistance`).

| KPI (calm / disrupt) | Non-robust (Greedy/MILP/Q-cl.) | DRO (exact) | WS-DRO (Q-classical) |
|---|---|---|---|
| COF increase (pp) ↑ | 2.9–3.2 / 2.7–2.8 | **3.5 / 3.2** | 3.2 / 3.1 |
| Net saving ($K) ↑ | 145–157 / 137–142 | 175 / 169 | 164 / **171** |
| Fill-penalty fines ($) ↓ | 1000–1038 / 1196–1212 | 888 / 1075 | **871 / 1054** |
| Avg distance (mi) ↓ | 877–934 | 1206 | 1020 |

- Every method beats do-nothing on service, value and fines. The **robust plans win 3 of 4 Nestlé
  KPIs** (COF, net saving, fines) by diverting more orders — the trade-off is **longer average
  distance**. **WS-DRO captures most of the exact DRO's benefit at ~185 fewer miles**, and under
  disruption it even **edges DRO on net saving** ($171k vs $169k).
- These four are unchanged by the robustness knob — they explain *how* the robust plans win
  (aggressive diverting → more fill, fewer fines, at higher distance/shipping).

## What about quantum?

- The **quantum-classical methods track their classical twins** — Q-classical (nominal) ≈ MILP
  (nominal), and WS-DRO ≈ / slightly ≥ the exact DRO. The win in Case 2 comes from the **robust
  formulation** (CVaR + cross-validated Wasserstein radius), *not* from the quantum layer.
- On the assignment itself quantum shows **no speedup**: every QUBO oracle (SA / tabu / QAOA /
  CVaR-QAOA / XY-mixer) reaches the same optimum, just slower. We report this plainly. The genuine
  quantum opportunity is **QAE-accelerated risk (CVaR) evaluation** and the **last-mile routing**
  layer — see `report/literature/`. QUBO/QAOA remains the **portable, hardware-ready interface**.

---

## Layout
```
WISER_DOM_Submission/
├── run_compare.py    fits all 5 methods once, scores both worlds + Nestlé KPIs, builds all figures
├── make_figures.py   builds all four figures (cost + Nestlé) from the results/ CSVs
├── src/              dom_data.py · dom_model.py · dom_dro.py (DRO, WS-DRO, QUBO/QAOA)
├── case1_normal/     case1_normal.ipynb + results/ (case1_[nestle_]results/summary.csv)
├── case2_disruption/ case2_disruption.ipynb + results/ (case2_[nestle_]results/summary.csv)
├── figures/          case1_normal.png · case2_disruption.png   (cost & robustness, 4 KPIs × 5 methods)
│                     case1_nestle.png · case2_nestle.png       (Nestlé scorecard, 4 KPIs × 5 methods)
├── report/           technical report + deck + summary (+ literature/ PDFs)
└── DOM-data/         provided anonymized Nestlé data pack
```
Tools: Python 3.12 · pandas · SciPy · OR-Tools (CBC) · Qiskit / qiskit-aer · D-Wave neal.
