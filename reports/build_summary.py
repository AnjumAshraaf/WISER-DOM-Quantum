"""Generate the 2-page business + technical summary (.docx) for the DOM challenge."""
import os
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(REPO, "reports", "WISER_DOM_2page_Summary.docx")

NAVY = RGBColor(0x14, 0x1B, 0x3A)
BLUE = RGBColor(0x1e, 0x40, 0xaf)
MUTE = RGBColor(0x6B, 0x72, 0x80)

doc = Document()
sec = doc.sections[0]
sec.page_width, sec.page_height = Inches(8.5), Inches(11)
sec.top_margin = sec.bottom_margin = Inches(0.7)
sec.left_margin = sec.right_margin = Inches(0.85)
st = doc.styles["Normal"]
st.font.name = "Calibri"; st.font.size = Pt(10.5)
st.paragraph_format.space_after = Pt(5); st.paragraph_format.line_spacing = 1.03


def h(text):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(7); p.paragraph_format.space_after = Pt(3)
    r = p.add_run(text); r.bold = True; r.font.size = Pt(13); r.font.color.rgb = BLUE
    return p


def body(text):
    return doc.add_paragraph(text)


def tp(lead, rest):
    p = doc.add_paragraph(); p.paragraph_format.space_after = Pt(4)
    r = p.add_run(lead); r.bold = True
    p.add_run(rest); return p


# ---- title ----
t = doc.add_paragraph(); t.alignment = WD_ALIGN_PARAGRAPH.LEFT
r = t.add_run("Distributed Order Management — Business & Technical Summary")
r.bold = True; r.font.size = Pt(19); r.font.color.rgb = NAVY
t.paragraph_format.space_after = Pt(2)
sp = doc.add_paragraph()
rs = sp.add_run("WISER × Nestlé Global Quantum + AI Challenge 2026")
rs.italic = True; rs.font.size = Pt(11.5); rs.font.color.rgb = MUTE
sp.paragraph_format.space_after = Pt(8)

# ---- 1 ----
h("1. The business problem")
body("Distributed Order Management (DOM) decides how customer orders are fulfilled across a network of "
     "distribution centers (DCs). Each order has a default DC. When that DC cannot fully fill it — because of "
     "limited inventory, throughput, dock, or labor capacity — a planner may divert the order to an alternate DC "
     "that holds the stock. The objective is to maximize fulfillment value while balancing revenue, shipping cost, "
     "and penalties for unmet demand. Done manually across hundreds of orders and multiple DCs, this is slow, "
     "inconsistent, and leaves money on the table — which is why an optimization-based recommender is valuable. "
     "The challenge data pack contains 8 DCs, 614 orders, and 1,110 SKUs; of these, 359 are “focus orders” the "
     "default DC cannot fully fill and that are therefore candidates for a divert decision.")

# ---- 2 ----
h("2. Why it is a combinatorial optimization problem")
body("Each focus order must be assigned to one DC — its default or an alternate — subject to shared, finite "
     "resources: inventory per SKU, dock appointment slots, and throughput capacity. The choices interact: two "
     "orders competing for the same DC's stock cannot both be filled, so decisions cannot be made independently. "
     "The number of feasible assignments grows exponentially with the number of orders and DCs, so there is no "
     "spreadsheet or closed-form answer. This is the classic structure of constrained binary optimization "
     "(assignment / weighted set-selection), which is NP-hard in general and demands purpose-built solvers.")

# ---- 3 ----
h("3. Why advanced optimization methods are relevant")
body("Because the solution space is exponential, the choice of method drives both decision quality and how the "
     "approach scales:")
tp("Exact solvers (mixed-integer programming) ", "produce optimal decisions for the implemented formulation and a quality benchmark to "
   "measure everything else against.")
tp("Heuristics (greedy, local search) ", "produce fast, transparent, near-optimal answers that scale gracefully.")
tp("Quantum / quantum-inspired ", "methods use the fact that a selected binary subproblem maps onto a "
   "QUBO — the native form for QAOA and annealing — making DOM a meaningful testbed for emerging hardware.")
body("Framing DOM this way lets Nestlé benchmark solution quality against transparent baselines and keep one "
     "formulation portable across classical and quantum backends.")

# ---- 4 ----
h("4. Key trade-offs")
tp("Solution quality vs. runtime.  ", "A greedy heuristic answers instantly but, in our tests, captured only 91% "
   "of the optimal divert value — an 8.9% gap. The implemented exact surrogate solver closes that gap and still runs in milliseconds at "
   "this scale, so here quality and speed both favor the exact method. As instances grow, the exact solver's time "
   "increases and heuristics become the practical choice — the quality/runtime balance is size-dependent.")
tp("Exact solvers vs. heuristics.  ", "Exact optimization guarantees the best answer for the implemented formulation and a certificate of "
   "optimality; heuristics guarantee speed and simplicity but no optimality bound. The robust pattern is to use "
   "the exact solver as the anchor and to warm-start or fall back to heuristics as the problem scales.")
tp("Noisy quantum hardware vs. simulators.  ", "Simulators reproduce ideal quantum behavior for small problems — "
   "we verified QAOA reaches the exact optimum of a reduced 9-qubit subset — but are limited to roughly 30 qubits and "
   "run far slower than classical solvers. Real NISQ hardware adds noise and connectivity limits, and encoding "
   "constraints as penalties can produce hundreds of qubits in an illustrative scaling projection. There is no quantum advantage "
   "for this problem at realistic scale today; the value of the quantum track is a correct, hardware-portable "
   "formulation rather than a speedup.")

# ---- 5. results table ----
h("5. What we found")
tbl = doc.add_table(rows=1, cols=4); tbl.style = "Light Grid Accent 1"
tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
widths = [2.6, 1.1, 1.9, 1.4]
for j, (hd, w) in enumerate(zip(["Approach", "Diverts", "Net value", "Gain vs A"], widths)):
    c = tbl.rows[0].cells[j]; c.width = Inches(w); c.paragraphs[0].add_run(hd).bold = True
for row in [["Baseline A (default)", "0", "$83,987,930", "—"],
            ["Baseline B (greedy)", "17", "$84,208,566", "+$220,636"],
            ["MILP (exact)", "17", "$84,230,080", "+$242,150"]]:
    cells = tbl.add_row().cells
    for j, (v, w) in enumerate(zip(row, widths)):
        cells[j].width = Inches(w); cells[j].paragraphs[0].add_run(v)
doc.add_paragraph()

# ---- 6. bottom line ----
h("6. Bottom line")
body("Casting DOM as constrained binary optimization turns a manual, error-prone divert process into a "
     "transparent, benchmarked recommender. On the challenge data, optimized diverts add $242,150 of net value — "
     "17 diverts serving 5,852 additional cases — over doing nothing, with the exact solver both the most accurate "
     "and the fastest at this scale. Quantum and quantum-inspired methods reproduce the reduced-subset optimum "
     "and provide a portable encoding for the future, but offer no advantage yet — a limitation we report openly. "
     "The result is a decision tool a planner can trust and a formulation that travels with the hardware.")

doc.save(OUT)
print("wrote", OUT)
