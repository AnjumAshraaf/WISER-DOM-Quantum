# Quantum Optimization for Distributed Order Management (DOM)

**WISER × Nestlé Global Quantum + AI Challenge 2026**

A reproducible pipeline that decides how to **divert** customer orders across distribution
centers (DCs) to maximize fulfillment value. It benchmarks a ladder of solvers — a
do-nothing baseline, a greedy heuristic, an exact MILP for the documented surrogate, and a quantum/QUBO
implementation (QAOA + simulated annealing) — on an anonymized Nestlé proof-of-concept
data pack.

---

## TL;DR results

| Approach | Diverts | Net value | Fill rate (COF) | Gain vs Baseline A |
|---|---:|---:|---:|---:|
| Baseline A — default assignment | 0 | $83,987,930 | 98.73% | — |
| Baseline B — greedy heuristic | 17 | $84,208,566 | 98.96% | +$220,636 |
| **MILP — exact (OR-Tools/CBC)** | 17 | **$84,230,080** | 98.99% | **+$242,150** |

- The greedy heuristic captures **91.1%** of the exact optimum (an 8.9% value gap).
- The reduced QUBO ground state **matches an exact OR-Tools solution** on the same tractable 9-qubit subset;
  QAOA and simulated annealing both reach the optimum — but with **no quantum advantage**
  at this scale (the reported single-run QAOA runtime is illustrative and much slower than the classical subset solve).
- Recommended action: **17 diverts, +$242,150 net benefit, 5,852 additional cases served.**

---

## The problem in one paragraph

Each order has a *default DC*. When that DC cannot fully fill it (limited inventory,
throughput, dock, or labor capacity), a planner may *divert* the order to an alternate DC.
Diverting trades higher shipping cost against captured revenue and avoided penalties, under
shared, finite resources. We isolate the **359 focus orders** the default DC cannot fill and
decide, for each, whether and where to divert — a constrained binary optimization problem.

---

## Repository layout

```
WISER/
├── README.md                     ← this file
├── requirements.txt              ← Python dependencies
├── src/
│   ├── dom_data.py               ← data loaders (paths + typed loading)
│   └── dom_model.py              ← shared scoring engine, baselines, divert-instance builder
├── notebooks/                    ← run in order
│   ├── 01_data_understanding_baseline.ipynb   Data dictionary + Baseline A
│   ├── 02_baseline_greedy.ipynb               Greedy heuristic (walk-through)
│   ├── 02b_scorecard_reconcile.ipynb          Canonical full-universe scorecard
│   ├── 03_milp_exact.ipynb                    Exact MILP (optimality anchor)
│   ├── 04_qubo_quantum.ipynb                  QUBO + QAOA + simulated annealing
│   ├── 05_reporting.ipynb                     Figures + planner view
│   └── 06_exact_cover_vs_lp.ipynb             Advanced task #7: exact-cover (IP) vs LP
├── outputs/                      ← generated artifacts (CSVs + figures)
│   ├── scorecard.csv             ← headline comparison table
│   ├── data_dictionary.csv, focus_orders.csv
│   ├── baseline_B_decisions.csv, milp_decisions.csv
│   ├── quantum_subset*.csv, planner_view.csv, exact_cover_vs_lp.csv
│   └── figures/                  ← fig1–fig6 + planner_view.png
├── reports/                      ← submission deliverables
│   ├── WISER_DOM_Technical_Report.docx    (8 pages, deliverable #6)
│   ├── WISER_DOM_Slide_Deck.pptx          (7 slides, deliverable #6)
│   ├── WISER_DOM_2page_Summary.docx       (2 pages, deliverable #1)
│   └── build_report.py / build_deck.py / build_summary.py   (regenerate the above)
└── DOM-data/                     ← provided data pack (inputs + reference outputs)
```

---

## Quick start

```bash
# 1. Create the environment (Python 3.12 recommended)
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 2. Run the pipeline (notebooks are ordered; 02b is the canonical scorecard step)
jupyter nbconvert --to notebook --execute --inplace notebooks/01_data_understanding_baseline.ipynb
jupyter nbconvert --to notebook --execute --inplace notebooks/02b_scorecard_reconcile.ipynb
jupyter nbconvert --to notebook --execute --inplace notebooks/03_milp_exact.ipynb
jupyter nbconvert --to notebook --execute --inplace notebooks/04_qubo_quantum.ipynb   # QAOA step ~2–3 min
jupyter nbconvert --to notebook --execute --inplace notebooks/05_reporting.ipynb
jupyter nbconvert --to notebook --execute --inplace notebooks/06_exact_cover_vs_lp.ipynb   # optional advanced task

# 3. (Optional) regenerate the submission documents
python reports/build_report.py
python reports/build_deck.py
python reports/build_summary.py
```

Or open the notebooks in VS Code / Jupyter and run them top to bottom. Every notebook writes
its results to `outputs/`, so later notebooks read the earlier notebooks' CSVs.

> **Note on solvers:** the exact model uses OR-Tools' native CBC backend (works on Apple
> Silicon); PuLP's bundled CBC is x86-only and is not used. The quantum track uses Qiskit +
> Qiskit StatevectorSampler (ideal statevector sampling for QAOA) and D-Wave `neal` (simulated annealing).

---

## Method summary

- **Scoring (shared by every method).** `net value = captured revenue − shipping cost`,
  where captured revenue is order revenue weighted by the fraction of cases filled (COF).
  A divert must gain **≥ 5 percentage points of fill AND ≥ 100 additional cases**
  (Nestlé's rule). Implemented once in `src/dom_model.py`.
- **Baselines.** A = every order at its default DC; B = greedy sequential reassignment.
  Both scored on the identical full order universe (non-focus orders take inventory
  priority) so the comparison is apples-to-apples.
- **Exact MILP.** Binary `y[o,d]` = divert order *o* to DC *d*, modeled as an increment over
  Baseline A (so the optimum can never be worse than doing nothing). Objective maximizes
  total divert gain subject to one-DC-per-order, inventory, and dock constraints. 46
  variables, solved to provable optimality for the documented horizon-level surrogate in ~0.01s.
- **Quantum / QUBO.** A deliberately reduced six-order surrogate is encoded as a QUBO (constraints → penalty terms
  with slack bits) and solved on a tractable subset by an exact ground-state solver, QAOA,
  and simulated annealing. The reduced QUBO optimum is cross-checked against an OR-Tools model of the same subset.
- **Exact-cover vs LP (advanced task #7).** On a small knapsack-style instance, a weighted
  exact-cover (integer set-partitioning) model is compared with its deterministic LP
  relaxation. The LP splits one order and yields a 3.0% higher upper bound; the assignment
  structure is totally unimodular, so it is the shared-capacity knapsack that creates the
  integrality gap.

---

## Deliverables map (challenge tasks → artifacts)

| Challenge deliverable | Where it lives |
|---|---|
| #1 Business + technical summary (2 pp) | `reports/WISER_DOM_2page_Summary.docx` |
| #2 Data understanding + baselines | Notebooks 01–02b, `outputs/data_dictionary.csv`, `scorecard.csv` |
| #3 Mathematical formulation | Notebook 03, report §5 |
| #4 Quantum / hybrid implementation | Notebook 04 |
| #5 Evaluation + scalability/noise | Notebooks 03–05, report §6 & §8 |
| #6 Technical report | `reports/WISER_DOM_Technical_Report.docx` |
| #6 Slide deck | `reports/WISER_DOM_Slide_Deck.pptx` |
| #6 Runnable notebooks + repo | `notebooks/`, `src/`, `outputs/` |
| #6 One-page planner view | `outputs/figures/planner_view.png`, `outputs/planner_view.csv` |
| #7 (optional) Exact-cover vs LP comparison | Notebook 06, `outputs/exact_cover_vs_lp.csv` |

---

## Assumptions & limitations (documented)

Baselines use a single sourceable inventory pool per DC×SKU (peak over the horizon; not
time-phased), an implicit lost-sale penalty for unfilled demand, and all-or-nothing
per-order assignment. Throughput is reported but enforced softly in the baseline; the MILP
enforces inventory and dock hard. See `dom_model.ASSUMPTIONS` and report §10 for the full
list. These are deliberate, transparent simplifications that can be tightened without
changing the framework.

## Data privacy

Uses only the anonymized challenge data pack. Do not publish raw operational data, customer
identifiers, or DC-level confidential details outside the authorized challenge environment.

## Tools

Python 3.12 · pandas · NumPy · SciPy · OR-Tools · PuLP · Qiskit StatevectorSampler /
qiskit-algorithms / qiskit-optimization · D-Wave dimod + neal · matplotlib · python-docx ·
python-pptx.

## Fast offline validation

Run the offline validator:

```bash
python scripts/validate_published_outputs.py
```

It uses only Python standard library and reports the known rounding difference between the planner row total `$242,151` and the full-precision MILP result `$242,150`.

## Real IBM QPU experiment

A reduced six-option, nine-qubit p=1 QAOA circuit was executed on `ibm_kingston` with 4,096 shots. The run produced 95.29% feasible shots and observed the exact reduced optimum in 2.56% of shots. See [the hardware experiment report](docs/IBM_QPU_HARDWARE_RESULT.md). This is not the full DOM model and does not demonstrate quantum advantage.
