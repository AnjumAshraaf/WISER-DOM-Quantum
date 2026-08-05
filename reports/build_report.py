"""Generate the WISER x Nestle DOM technical report as a .docx with embedded figures."""
import os
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIG = os.path.join(REPO, "outputs", "figures")
OUT = os.path.join(REPO, "reports", "WISER_DOM_Technical_Report.docx")

BLUE = RGBColor(0x1e, 0x40, 0xaf)
doc = Document()

# ---- page + base style (US Letter, 1" margins) ----
sec = doc.sections[0]
sec.page_width, sec.page_height = Inches(8.5), Inches(11)
for m in ("top_margin", "bottom_margin", "left_margin", "right_margin"):
    setattr(sec, m, Inches(1))
normal = doc.styles["Normal"].font
normal.name, normal.size = "Calibri", Pt(10.5)


def h(text, level=1):
    p = doc.add_heading(text, level=level)
    for r in p.runs:
        r.font.color.rgb = BLUE
    return p


def para(text, italic=False, bold=False, size=None):
    p = doc.add_paragraph()
    r = p.add_run(text)
    r.italic, r.bold = italic, bold
    if size:
        r.font.size = Pt(size)
    return p


def bullet(text, bold_lead=None):
    p = doc.add_paragraph(style="List Bullet")
    if bold_lead:
        p.add_run(bold_lead).bold = True
    p.add_run(text)
    return p


def figure(fname, caption, width=6.0):
    doc.add_picture(os.path.join(FIG, fname), width=Inches(width))
    doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    c = doc.add_paragraph()
    c.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = c.add_run(caption); r.italic = True; r.font.size = Pt(9)


def table(headers, rows, widths):
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Light Grid Accent 1"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for j, (htext, w) in enumerate(zip(headers, widths)):
        cell = t.rows[0].cells[j]
        cell.width = Inches(w)
        cell.paragraphs[0].runs
        run = cell.paragraphs[0].add_run(htext); run.bold = True
    for row in rows:
        cells = t.add_row().cells
        for j, (val, w) in enumerate(zip(row, widths)):
            cells[j].width = Inches(w)
            cells[j].paragraphs[0].add_run(str(val))
    return t


# ============================ TITLE ============================
title = doc.add_heading("Quantum Optimization for Distributed Order Management", level=0)
for r in title.runs:
    r.font.color.rgb = BLUE
sub = para("WISER × Nestlé Global Quantum+AI Challenge 2026 — Technical Report")
sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
for r in sub.runs:
    r.bold = True; r.font.size = Pt(12)
meta = para("A benchmark of classical, exact, and quantum/quantum-inspired solvers for order-divert decisions")
meta.alignment = WD_ALIGN_PARAGRAPH.CENTER
for r in meta.runs:
    r.italic = True

# ============================ 1. EXEC SUMMARY ============================
h("1. Executive Summary")
para("Distributed Order Management (DOM) decides how customer orders are fulfilled across a network of "
     "distribution centers (DCs). When an order's default DC lacks the inventory, throughput, or dock "
     "capacity to fill it, planners may divert the order to an alternate DC. The objective is to maximize "
     "fulfillment value while balancing revenue, shipping cost, and penalties for unmet demand.")
para("We formulate DOM as a constrained binary optimization problem and benchmark a ladder of solvers on "
     "an anonymized Nestlé proof-of-concept data pack (8 DCs, 614 orders, 1,110 SKUs). Of these, 359 "
     "are “focus orders” that the default DC cannot fully fill — the orders eligible for a divert decision.")
bullet(" every order kept at its default DC — net value $83.99M, 98.73% fill rate.", bold_lead="Baseline A (do-nothing):")
bullet(" 17 diverts, +$220,636 net value.", bold_lead="Baseline B (greedy heuristic):")
bullet(" 17 diverts, +$242,150 net value, solved to optimality for the documented horizon-level surrogate in 0.012s.", bold_lead="Exact MILP:")
bullet(" a reduced six-order surrogate encoded as a QUBO; QAOA and simulated annealing both reach the exact optimum "
       "on a tractable 9-qubit subset.", bold_lead="Quantum / QUBO:")
para("Two headline findings for evaluation. First, the greedy heuristic captures only 91.1% of the exact "
     "optimum — an 8.9% value gap that a rigorous optimizer closes in milliseconds. Second, the QUBO "
     "reduced ground state matches an exact OR-Tools subset solution, validating the reduced encoding; the reported QAOA runtime is "
     "much slower than the classical subset solve: there is no quantum advantage at this scale, and we say so "
     "plainly. The deliverable value of the quantum track is a correct, hardware-portable formulation, not a speedup.")

# ============================ 2. PROBLEM ============================
h("2. Business Problem and Why It Is a Combinatorial Optimization")
para("Each order has a default DC. Static allocation rules cause low fill rates, penalties, and stock-outs "
     "when the default DC runs short. Manually diverting orders — checking inventory, labor, docks, and lead "
     "times across DCs — is slow and error-prone. Diverting is a trade-off: an alternate DC may hold the stock "
     "but sits farther from the customer (higher shipping cost) and has its own inventory, throughput, and dock "
     "limits.")
para("The decision — for each of hundreds of focus orders, choose one of several DCs (or none) subject to "
     "shared, limited resources — is a classic combinatorial optimization problem. The number of feasible "
     "assignments grows exponentially, so heuristics and exact solvers, rather than manual rules, are the right "
     "tools. This structure (binary assignment under linear resource constraints) is also exactly what maps onto "
     "QUBO / quantum optimization, motivating the challenge.")

# ============================ 3. DATA ============================
h("3. Data Understanding")
para("The data pack contains five input tables and two reference-output files (Nestlé's own divert "
     "recommendations, used only for cross-checking). A full machine-generated data dictionary is produced in "
     "Notebook 01 (outputs/data_dictionary.csv).")
table(["Table", "Role in the model"],
      [["Orders (25,193 lines / 614 orders)", "SKU demand, cases, revenue, default DC, destination zip, FTL flags"],
       ["Inventory / capacity planning (377k rows)", "Available inventory per DC × SKU × date"],
       ["Throughput capacity", "Case-pick / pallet-pick capacity per DC per day"],
       ["Dock capacity", "Loading-dock appointment slots per DC per day"],
       ["Shipping cost", "Cost and distance from each DC to each destination zip"],
       ["Reference outputs (order & SKU level)", "Nestlé's recommended diverts — external validation"]],
      [2.5, 4.0])
para("")
para("Focus orders. We reproduce the business rule that a focus order is an open order the default DC cannot "
     "fully fill (flagged IsInvAvail = N). This yields 359 focus orders — the only orders subject to a divert "
     "decision. All other orders remain at their default DC in every scenario, so they cancel out of comparisons.")

# ============================ 4. BASELINES ============================
h("4. Classical Baselines")
para("Every method is scored with a single, shared function (src/dom_model.py): net value = captured revenue "
     "− shipping cost, where captured revenue is order revenue weighted by the fraction of cases filled (COF, "
     "the fill-rate metric). A Nestlé rule gates diverts: an order is only diverted if it gains ≥ 5 percentage "
     "points of fill AND ≥ 100 additional cases at the alternate DC.")
bullet(" every focus order stays at its default DC. This is the do-nothing benchmark.", bold_lead="Baseline A (default assignment):")
bullet(" focus orders are processed by largest potential net-value gain; each is diverted to the best "
       "feasible alternate DC that clears the 5%/100-case rule and has inventory and a free dock slot.",
       bold_lead="Baseline B (greedy reassignment):")
para("To keep the comparison fair, both baselines are scored on the identical full order universe: non-focus "
     "orders take inventory priority (matching Nestlé's soft-allocation rule), and focus decisions are made on "
     "the remaining inventory. Because the non-focus footprint is identical for A and B, the net-value difference "
     "is exactly the value the diverts create.")
figure("fig1_net_value_gain.png", "Figure 1. Net-value gain over Baseline A. Greedy adds $220,636; the exact MILP adds $242,150.", 5.2)
figure("fig2_fillrate_shipping.png", "Figure 2. Fill rate (COF) and total shipping cost by method.", 6.4)

# ============================ 5. FORMULATION ============================
h("5. Mathematical Formulation (Exact MILP)")
para("We model the divert decision as an increment over Baseline A: every focus order stays at its default DC "
     "unless diverting strictly improves it. This guarantees the optimum is at least as good as doing nothing "
     "and keeps the model on the same basis as the baselines.")
para("Decision variables.  y[o,d] ∈ {0,1} for each eligible alternate DC d of focus order o; y[o,d] = 1 means "
     "order o is diverted to d. Not diverting (all y = 0) leaves the order at its default DC.", italic=False)
para("Coefficients (computed on inventory left after non-focus orders are served):")
bullet(" net value of serving order o at its default DC (its Baseline-A contribution).", bold_lead="base[o] =")
bullet(" gain of diverting o to d = (captured revenue − shipping)[o,d] − base[o]. A variable exists only "
       "if gain > 0 and the 5%/100-case rule passes.", bold_lead="gain[o,d] =")
bullet(" units of SKU s that order o consumes at d.", bold_lead="f[o,d,s] =")
para("Objective.  maximize  Σ base[o]  +  Σ gain[o,d] · y[o,d]   (the constant is Baseline A; the model "
     "optimizes the added divert gain).")
para("Constraints.")
bullet(" Σ_d y[o,d] ≤ 1  — divert each order to at most one alternate.", bold_lead="(1) One DC per order:")
bullet(" Σ_{o,d} f[o,d,s] · y[o,d] ≤ avail[d,s]  for every DC×SKU — no over-committing inventory.",
       bold_lead="(2) Inventory:")
bullet(" Σ_o y[o,d] ≤ dock[d]  — one order needs one dock appointment.", bold_lead="(3) Dock capacity:")
para("The model has 46 binary variables across 23 focus orders that have an eligible alternate, and is solved "
     "to optimality for the documented horizon-level surrogate with OR-Tools/CBC in 0.012 seconds. A built-in assertion confirms the optimal focus "
     "net value computed two independent ways agrees, so the accounting is trustworthy.")

# ============================ 6. RESULTS ============================
h("6. Results and Evaluation")
table(["Approach", "Diverts", "Net value", "Fill rate", "Gain vs A"],
      [["Baseline A (default)", "0", "$83,987,930", "98.73%", "—"],
       ["Baseline B (greedy)", "17", "$84,208,566", "98.96%", "+$220,636"],
       ["MILP (exact, CBC)", "17", "$84,230,080", "98.99%", "+$242,150"]],
      [2.3, 1.0, 1.9, 1.2, 1.6])
para("")
para("Both greedy and the MILP select 17 diverts, but the MILP chooses a better combination — same fill, lower "
     "shipping, higher net value. The key evaluation number: the greedy heuristic captures 91.1% of the exact "
     "optimum's divert value, leaving an 8.9% gap. For an instance this small the exact solver is both better and "
     "faster, so it is the right production choice; the greedy remains a useful transparent reference and a "
     "warm-start for larger instances.")
figure("fig3_optimality_gap.png", "Figure 3. The greedy heuristic captures 91% of the exact optimum (8.9% gap).", 5.5)

# ============================ 7. QUANTUM ============================
h("7. Quantum and Quantum-Inspired Implementation")
para("We encode a deliberately reduced six-order divert surrogate as a QUBO (Quadratic Unconstrained Binary Optimization), the "
     "native form for gate-based QAOA and quantum annealing. Capacity constraints become quadratic penalty terms "
     "with binary slack bits; the penalty weight exceeds any achievable gain so infeasible states are never "
     "optimal. qiskit-optimization builds the penalized QUBO automatically.")
para("On a tractable 9-qubit subset (6 top-gain focus orders competing for the two most-contended DCs, with a "
     "binding divert cap), we solve three ways and compare against an exact OR-Tools solution of that same reduced subset:")
table(["Solver", "Objective", "Feasible", "% of optimum", "Runtime"],
      [["Exact ground state (classical)", "$178,088", "Yes", "100%", "0.012s"],
       ["QAOA (StatevectorSampler, p=2)", "$178,088", "Yes", "100%", "138s"],
       ["Simulated annealing (neal)", "$178,088", "Yes", "100%", "0.032s"]],
      [2.7, 1.3, 1.0, 1.3, 1.0])
para("")
para("The reduced QUBO ground state matches the exact OR-Tools solution for the same subset, validating that reduced encoding. "
     "QAOA reaches the reduced-subset optimum; its reported single-run runtime is much slower than the classical subset solve — the "
     "essential trade-off the challenge asks us to expose.")
figure("fig4_quantum_runtime.png", "Figure 4. All three solvers reach the optimum on the 9-qubit subset; runtime is the trade-off (log scale).", 5.8)

# ============================ 8. SCALING ============================
h("8. Scalability and Quantum-Advantage Assessment")
para("Problem size grows with (focus orders × eligible alternate DCs), and every ≤ capacity constraint adds "
     "⌈log2(C+1)⌉ slack qubits. An illustrative 359-order scenario projects to roughly 700 logical qubits under the stated option-and-slack assumptions — far beyond a "
     "statevector simulator (~30 qubits) and beyond useful noisy hardware once error-correction overhead is "
     "included.")
figure("fig5_qubit_scaling.png", "Figure 5. Illustrative qubit projection under stated option-and-slack assumptions — motivating decomposition.", 5.6)
para("Is there a quantum advantage? Not for this problem at this scale, and our results demonstrate it. The "
     "classical MILP is solved to optimality in milliseconds, so there is no runtime for quantum to improve on. "
     "Generic assignment / knapsack structure has no known quantum speedup (unlike factoring or unstructured "
     "search), and NISQ noise plus slack-qubit overhead make gate-based QAOA impractical here. A quantum edge "
     "would require instances where classical exact and heuristic methods both fail within the time budget, "
     "fault-tolerant hardware, and an algorithm with a proven edge for this structure — none of which hold today.")
para("The realistic path to scale is classical or quantum-inspired: decomposition by DC/day, batching focus "
     "orders, column reduction, and warm-starting the exact solver with the greedy solution. Simulated annealing "
     "is a strong, deployable fallback now; gate-based quantum remains a research direction whose value here is a "
     "correct, portable problem encoding rather than a performance gain.")

# ============================ 9. PLANNER VIEW ============================
h("9. Planner Recommendations")
para("The exact solver recommends 17 diverts delivering 5,852 additional cases served and $242,150 of net "
     "benefit. The largest opportunity is only 27.4% fillable at its default DC and "
     "becomes 100% fillable at an alternate DC — worth $138,803 alone.")
figure("planner_view.png", "Figure 6. Planner view — the recommended diverts in business terms (from DC, to DC, fill-rate lift, extra cases, net benefit).", 6.3)

# ============================ 10. ASSUMPTIONS ============================
h("10. Assumptions and Limitations")
bullet(" a single sourceable pool per DC×SKU (peak availability over the horizon); daily replenishment "
       "is not time-phased in the baseline.", bold_lead="Inventory:")
bullet(" net value = captured revenue − shipping cost; unfilled demand is an implicit lost-sale penalty. "
       "Explicit customer fines are available in the data and can be added.", bold_lead="Objective:")
bullet(" all-or-nothing per (order, DC); this can slightly understate combined fill versus a fractional "
       "transportation LP (an optional advanced comparison).", bold_lead="Assignment:")
bullet(" throughput case/pallet-pick limits are reported but enforced softly in the baseline; the MILP "
       "enforces inventory and dock hard.", bold_lead="Capacity:")
para("These are deliberate, documented simplifications that keep the baselines transparent and the models "
     "tractable; each can be tightened in the MILP without changing the framework.")

# ============================ 11. CONCLUSION ============================
h("11. Conclusion and Future Work")
para("We deliver an end-to-end, reproducible DOM pipeline: data understanding, two transparent baselines, an "
     "exact binary optimization anchor, and a validated reduced quantum/QUBO encoding solved by QAOA and simulated "
     "annealing. The greedy heuristic leaves 8.9% of divert value on the table; the exact solver captures it in "
     "milliseconds; and quantum methods reproduce the optimum on small instances without offering an advantage at "
     "realistic scale. Future work: time-phased inventory, explicit penalty/fine modeling, an exact-cover vs. LP "
     "comparison, demand/inventory uncertainty for robust recommendations, and decomposition/batching to push the "
     "quantum-inspired track toward the full instance.")
para("Reproducibility. All results are generated by Notebooks 01–05 against src/dom_model.py, with outputs "
     "written to outputs/. Tools: Python 3.12, pandas, OR-Tools, Qiskit StatevectorSampler, and D-Wave neal.", italic=True, size=9)

doc.save(OUT)
print("wrote", OUT)
