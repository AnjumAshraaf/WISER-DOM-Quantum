# Distributed Order Management — a quantum and robust optimization study

**WISER x Nestle Global Quantum + AI Challenge 2026**

[![Open the interactive walkthrough in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/AnjumAshraaf/WISER-DOM-Quantum/blob/main/walkthrough.ipynb)

**Interactive walkthrough (no install):** open [`walkthrough.ipynb` in Google Colab](https://colab.research.google.com/github/AnjumAshraaf/WISER-DOM-Quantum/blob/main/walkthrough.ipynb)
and choose **Runtime → Run all**. It tours the whole project in under a minute — the figures, the KPI
tables, and the real IBM quantum-hardware result — reading the committed outputs, so nothing needs to
be set up. See [Presentation and walkthrough](#presentation-and-walkthrough) below.

This repository is our team's final submission for the Distributed Order Management (DOM)
challenge. We attack the problem from two complementary directions and report both honestly:

1. **Value-maximization pipeline** — a solver ladder (do-nothing, greedy, exact MILP, QUBO/QAOA)
   that maximizes fulfillment value on the anonymized Nestle data, taken all the way to a run on
   **real IBM quantum hardware**.
2. **Robust extension** — a distributionally-robust re-framing that stress-tests the same
   decision under disruption (inventory shortfalls and demand surges), and a quantum-classical
   robust solver, in `robust_benchmark/`.

Both tracks reach the same honest conclusion on quantum: at this problem size quantum shows **no
advantage** on the assignment itself. The QUBO/QAOA path is a faithful, hardware-portable
interface, and the value comes from the classical exact solver and the robust formulation.

---

## Presentation and walkthrough

A **live, interactive prototype walkthrough** runs in the browser with no local setup:

- **Google Colab (one click):** [open `walkthrough.ipynb`](https://colab.research.google.com/github/AnjumAshraaf/WISER-DOM-Quantum/blob/main/walkthrough.ipynb) → **Runtime → Run all**. It clones this repo and displays the narrative, every figure, the KPI tables, and the real IBM quantum-hardware result. It reads the committed outputs, so it finishes in under a minute.
- **Read-only notebook views (no execution):** the executed case notebooks render with all outputs via nbviewer —
  [Case 1 (calm)](https://nbviewer.org/github/AnjumAshraaf/WISER-DOM-Quantum/blob/main/robust_benchmark/case1_normal/case1_normal.ipynb) ·
  [Case 2 (disruption)](https://nbviewer.org/github/AnjumAshraaf/WISER-DOM-Quantum/blob/main/robust_benchmark/case2_disruption/case2_disruption.ipynb).
- **Slides:** the deck is in `reports/WISER_DOM_Slide_Deck.pptx` (and the robust track's deck in `robust_benchmark/report/`).

---

## The challenge in one paragraph

Each customer order has a default distribution center (DC). When that DC cannot fully fill the
order, a planner can divert it to an alternate DC that has the stock. Diverting recovers revenue
that would otherwise be lost, but it adds shipping cost and consumes capacity that other orders
need. We isolate the focus orders the default DC cannot fill and decide, for each, whether and
where to divert. It is a constrained binary optimization problem under uncertain inventory and
demand.

---

## Track A — Value-maximization pipeline

Isolate the **359 focus orders**, then benchmark a ladder of solvers on `net value = captured
revenue - shipping cost`, where a divert must gain at least 5 percentage points of fill and at
least 100 additional cases (Nestle's rule).

| Approach | Diverts | Net value | Fill (COF) | Gain vs Baseline A |
|---|---:|---:|---:|---:|
| Baseline A — default assignment | 0 | $83,987,930 | 98.73% | — |
| Baseline B — greedy heuristic | 17 | $84,208,566 | 98.96% | +$220,636 |
| **MILP — exact (OR-Tools/CBC)** | 17 | **$84,230,080** | 98.99% | **+$242,150** |

- The greedy heuristic captures **91.1%** of the exact optimum (an 8.9% value gap the MILP closes).
- On a tractable **9-qubit** reduced subset, the QUBO ground state matches the exact OR-Tools
  solution, and QAOA and simulated annealing both reach that optimum, with **no quantum advantage**
  at this scale (the single-run QAOA time is illustrative and far slower than the classical solve).
- Recommended action: **17 diverts, +$242,150 net benefit, 5,852 additional cases served.**

Details: `notebooks/` (run in order; `02b` is the canonical scorecard), `outputs/`, and the
value-max reports in `reports/`.

## Track B — Robust extension (`robust_benchmark/`)

The value-max plan is tuned to one forecast. Track B re-frames the same divert decision as a
two-stage problem under uncertainty and asks a different question: what happens when inventory
and demand do not arrive as forecast. Five methods are fit once on a shared 20-order instance
(the largest at which the exact distributionally-robust MILP is tractable) and scored **out of
sample** on two worlds over three seeds, on the same four KPIs.

- **Case 1 (calm).** When inventory and demand match the forecast, the five methods tie on cost,
  worst-case cost and fill; they differ mainly in shipping (the robust plans divert more).
- **Case 2 (disruption, inventory x0.62, demand x1.12).** The robust methods' worst-case and mean
  cost fall about **5 percent** below the non-robust plans. The quantum-classical **WS-DRO**
  matches the exact CVaR-DRO's robustness at about **14 percent less shipping** and roughly **3x**
  the speed, and keeps running where the exact solver becomes intractable.
- We also report four **Nestle-scorecard KPIs** (COF increase, net saving, fill-penalty exposure,
  ship distance): the robust plans win service, saving and fines by diverting more, trading longer
  distance.

Full method, figures, notebooks and reports: **[`robust_benchmark/README.md`](robust_benchmark/README.md)**.
Reproduce with `python robust_benchmark/run_compare.py`.

## Real IBM QPU experiment

A reduced six-option, **nine-qubit** p=1 QAOA circuit was optimized locally (all three seeds
recovered the exact reduced optimum, $178,088) and then executed on **`ibm_kingston`** with 4,096
shots.

| Metric | Result |
|---|---:|
| Feasible shots | 3,903 / 4,096 (**95.3%**) |
| Exact-optimum shots | 105 / 4,096 (2.6%) |
| Best feasible gain observed | **$178,088** (the exact optimum) |
| Most frequent feasible / optimum | 94.5% |
| Mean over feasible shots / optimum | 74.6% |

This is a **real-hardware feasibility demonstration for the reduced surrogate**, not execution of
the full DOM model and not evidence of quantum advantage. Full writeup:
**[`docs/IBM_QPU_HARDWARE_RESULT.md`](docs/IBM_QPU_HARDWARE_RESULT.md)**; pipeline in
`scripts/hardware/`, public results in `hardware_results/`.

---

## Repository layout

```
├── README.md                     this file
├── requirements.txt
├── src/                          shared data loaders + scoring engine (value-max track)
├── notebooks/                    value-max pipeline, run in order (01, 02b, 03, 04, 05, 06)
├── outputs/                      generated CSVs + figures for the value-max track
├── reports/                      value-max technical report, deck, 2-page summary (+ builders)
├── scripts/
│   ├── hardware/                 IBM QPU preparation, preflight, and run scripts
│   └── validate_published_outputs.py   offline validator (stdlib only)
├── hardware_results/             public IBM QPU run metadata + decoded summary
├── docs/
│   ├── IBM_QPU_HARDWARE_RESULT.md      the hardware experiment
│   └── MODEL_SCOPE_AND_VALIDATION.md   scope, validation checks, authoritative headline
├── robust_benchmark/             distributionally-robust two-case extension (self-contained)
│   ├── run_compare.py, make_figures.py
│   ├── src/  case1_normal/  case2_disruption/  figures/  report/
└── DOM-data/                     anonymized challenge data pack (inputs + reference outputs)
```

## Quick start

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

The committed CSVs, figures and reports let you inspect every result without running anything.
To reproduce:

```bash
# Track A — value-max pipeline (notebooks in order; 02b is the canonical scorecard)
jupyter nbconvert --to notebook --execute --inplace notebooks/01_data_understanding_baseline.ipynb
jupyter nbconvert --to notebook --execute --inplace notebooks/02b_scorecard_reconcile.ipynb
jupyter nbconvert --to notebook --execute --inplace notebooks/03_milp_exact.ipynb
jupyter nbconvert --to notebook --execute --inplace notebooks/04_qubo_quantum.ipynb
jupyter nbconvert --to notebook --execute --inplace notebooks/05_reporting.ipynb

# Track B — robust benchmark (fits all methods, scores both worlds, ~10 min)
python robust_benchmark/run_compare.py

# Real hardware (needs an IBM Quantum account; see scripts/hardware/)
python scripts/hardware/prepare_dom_qaoa_p1_local.py
python scripts/hardware/run_dom_qaoa_p1_ibm_hardware.py
```

## Methods and tools

- **Scoring (Track A).** `net value = captured revenue - shipping cost`; captured revenue is
  order revenue weighted by fill (COF). Implemented once in `src/dom_model.py`.
- **Exact MILP.** Binary divert decisions modeled as an increment over Baseline A, maximizing
  divert gain subject to one-DC-per-order, inventory and dock constraints; solved to provable
  optimality for the documented horizon-level surrogate.
- **Quantum / QUBO.** A reduced subset is encoded as a QUBO (constraints as penalty terms with
  slack bits) and solved by an exact ground-state solver, QAOA (Qiskit StatevectorSampler), and
  simulated annealing (D-Wave `neal`), cross-checked against OR-Tools, then run on IBM hardware.
- **Robust (Track B).** Two-stage CVaR model solved exactly (Rockafellar-Uryasev MILP) and by
  **WS-DRO**, a Wasserstein-calibrated CVaR-DRO with a warm-started QUBO/QAOA refiner. Non-robust
  methods minimize expected cost; all methods train on the same belief sample (a fair SAA-vs-DRO
  test).
- Python 3.12, pandas, NumPy, SciPy, OR-Tools (CBC), Qiskit / qiskit-optimization /
  qiskit-algorithms, qiskit-ibm-runtime, D-Wave dimod + neal, matplotlib, python-docx, python-pptx.

## Limitations and next steps

- The exact MILP proves optimality for a **horizon-level surrogate**: one inventory pool per
  DC and SKU (peak over the horizon, not date-phased), all-or-nothing per-order assignment, and an
  implicit lost-sale penalty. It does not yet enforce date-phased replenishment, daily throughput,
  case/pallet-pick labor, lead-time or holiday rules, or explicit customer fine variables.
- Track B's fill rate is a unit fill, not Nestle's order-level or case-level COF, and its
  fill-penalty number is a documented proxy of the challenge schedule. Its instance is 20 orders
  (the exact DRO does not scale much past this); results average three seeds.
- The IBM run is a reduced nine-qubit surrogate, not the full model, and does not show quantum
  advantage.
- **Next steps:** date-phased inventory and throughput constraints; explicit penalty variables;
  cross-validated Wasserstein radius at larger scale; amplitude estimation for the CVaR (tail-risk)
  calculation, which has a known quadratic speedup; and a last-mile routing layer where quantum
  methods are more promising.

## Team contributions

- **Anjum Ashraaf** — anjumashraaf786@gmail.com — Hamad Bin Khalifa University, Qatar.
  Repository setup and the value-maximization pipeline: data understanding, baselines, the exact
  MILP anchor, the QUBO/QAOA notebook, the exact-cover vs LP task, and the initial technical
  report, deck and summary.
- **Muhammad Mudassar** — m.mudassar.4373@gmail.com — Government College University Lahore, Pakistan.
  The real IBM QPU experiment (reduced nine-qubit p=1 QAOA on `ibm_kingston`, with local
  preparation, preflight and decoding), and an independent validation and model-scope review
  (offline output validator, terminology and claims alignment, secret handling, and the
  scope/validation notes).
- **Syed Shahmir Kazmi** — shahmir.kazmi64@gmail.com — Hamad Bin Khalifa University, Qatar.
  The distributionally-robust extension in `robust_benchmark/`: the two-stage CVaR model and exact
  CVaR-MILP, the quantum-classical WS-DRO solver, the out-of-sample two-world benchmark, the
  Nestle-scorecard KPI reporting, the figures, and the regenerated reports.

## Data

`DOM-data/` is the anonymized challenge data pack provided by the WISER program for this challenge.
All committed outputs (CSVs, figures, reports, hardware results) are derived from it and contain no
real customer or distribution-center identifiers.
