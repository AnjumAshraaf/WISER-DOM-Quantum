"""Generate the WISER x Nestle DOM slide deck (.pptx) reusing the pipeline figures."""
import os
from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIG = os.path.join(REPO, "outputs", "figures")
OUT = os.path.join(REPO, "reports", "WISER_DOM_Slide_Deck.pptx")

# ---- palette (aligned with the report figures) ----
NAVY   = RGBColor(0x14, 0x1B, 0x3A)
BLUE   = RGBColor(0x25, 0x63, 0xEB)
GREEN  = RGBColor(0x05, 0x96, 0x69)
PURPLE = RGBColor(0x7C, 0x3A, 0xED)
INK    = RGBColor(0x1F, 0x29, 0x37)
MUTE   = RGBColor(0x6B, 0x72, 0x80)
WHITE  = RGBColor(0xFF, 0xFF, 0xFF)
ICE    = RGBColor(0xEE, 0xF2, 0xFF)
LIGHT  = RGBColor(0xF3, 0xF4, 0xF6)

prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
BLANK = prs.slide_layouts[6]
SW, SH = 13.333, 7.5


def slide(bg=WHITE):
    s = prs.slides.add_slide(BLANK)
    s.background.fill.solid()
    s.background.fill.fore_color.rgb = bg
    return s


def txt(s, l, t, w, h, text, size=16, bold=False, color=INK, align=PP_ALIGN.LEFT,
        italic=False, anchor=MSO_ANCHOR.TOP, spacing=1.0, font="Calibri"):
    tb = s.shapes.add_textbox(Inches(l), Inches(t), Inches(w), Inches(h))
    tf = tb.text_frame; tf.word_wrap = True; tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Inches(0.05); tf.margin_top = tf.margin_bottom = Inches(0.02)
    lines = text.split("\n")
    for i, ln in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align; p.line_spacing = spacing
        r = p.add_run(); r.text = ln
        r.font.size = Pt(size); r.font.bold = bold; r.font.italic = italic
        r.font.color.rgb = color; r.font.name = font
    return tb


def bullets(s, l, t, w, h, items, size=15, color=INK, gap=8, marker="—  ", mcolor=None):
    tb = s.shapes.add_textbox(Inches(l), Inches(t), Inches(w), Inches(h))
    tf = tb.text_frame; tf.word_wrap = True
    for i, it in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(gap); p.line_spacing = 1.05
        rm = p.add_run(); rm.text = marker
        rm.font.size = Pt(size); rm.font.bold = True; rm.font.name = "Calibri"
        rm.font.color.rgb = mcolor or BLUE
        if isinstance(it, tuple):
            lead, rest = it
            r1 = p.add_run(); r1.text = lead
            r1.font.size = Pt(size); r1.font.bold = True; r1.font.color.rgb = color; r1.font.name = "Calibri"
            r2 = p.add_run(); r2.text = rest
            r2.font.size = Pt(size); r2.font.color.rgb = color; r2.font.name = "Calibri"
        else:
            r = p.add_run(); r.text = it
            r.font.size = Pt(size); r.font.color.rgb = color; r.font.name = "Calibri"
    return tb


def card(s, l, t, w, h, fill=LIGHT, radius=True):
    shp = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE,
                             Inches(l), Inches(t), Inches(w), Inches(h))
    shp.fill.solid(); shp.fill.fore_color.rgb = fill
    shp.line.fill.background(); shp.shadow.inherit = False
    try:
        shp.adjustments[0] = 0.06
    except Exception:
        pass
    return shp


def stat(s, l, t, w, number, label, num_color=BLUE, num_size=40, lbl_color=MUTE):
    txt(s, l, t, w, 0.8, number, size=num_size, bold=True, color=num_color, align=PP_ALIGN.CENTER)
    txt(s, l, t + 0.82, w, 0.5, label, size=12.5, color=lbl_color, align=PP_ALIGN.CENTER)


def pic(s, path, l, t, w, h):
    s.shapes.add_picture(path, Inches(l), Inches(t), Inches(w), Inches(h))


# ============================================================ SLIDE 1 — TITLE
s = slide(NAVY)
txt(s, 0.9, 2.15, 11.5, 2.0,
    "Quantum Optimization for\nDistributed Order Management",
    size=46, bold=True, color=WHITE, spacing=1.02)
txt(s, 0.95, 4.25, 11, 0.5, "WISER × Nestlé Global Quantum + AI Challenge 2026",
    size=20, bold=True, color=RGBColor(0xCA, 0xDC, 0xFC))
txt(s, 0.95, 4.85, 11, 0.5,
    "Classical · Exact · Quantum — a benchmark of order-divert solvers",
    size=15, italic=True, color=RGBColor(0x9F, 0xB3, 0xE6))
# stat strip
for i, (n, lb) in enumerate([("8", "distribution centers"), ("614", "orders"),
                             ("359", "focus orders"), ("1,110", "SKUs")]):
    x = 0.95 + i * 3.0
    txt(s, x, 5.9, 2.7, 0.6, n, size=30, bold=True, color=WHITE)
    txt(s, x, 6.5, 2.7, 0.4, lb, size=12.5, color=RGBColor(0x9F, 0xB3, 0xE6))

# ============================================================ SLIDE 2 — PROBLEM
s = slide(WHITE)
txt(s, 0.7, 0.5, 12, 0.9, "The problem: when the default DC can't fill the order",
    size=32, bold=True, color=NAVY)
bullets(s, 0.7, 1.7, 6.0, 4.5, [
    ("Every order has a default DC. ", "Static rules cause low fill rates, penalties, and stock-outs when it runs short."),
    ("Diverting is the lever. ", "Move the order to an alternate DC that holds the stock."),
    ("But it is a trade-off. ", "Alternate DCs sit farther (higher shipping) and have their own inventory, throughput, and dock limits."),
    ("The goal. ", "Maximize revenue − shipping − penalties across hundreds of shared-resource decisions — a combinatorial optimization."),
], size=16, gap=12)
# simple 3-step flow on the right
steps = [("Order", "needs fulfillment", ICE, NAVY),
         ("Default DC", "short on inventory", RGBColor(0xFE,0xE2,0xE2), RGBColor(0x99,0x1B,0x1B)),
         ("Alternate DC", "divert to fill", RGBColor(0xD1,0xFA,0xE5), GREEN)]
cy = 1.9
for i, (t1, t2, fill, fg) in enumerate(steps):
    card(s, 7.6, cy, 4.4, 1.15, fill=fill)
    txt(s, 7.8, cy + 0.16, 4.0, 0.5, t1, size=19, bold=True, color=fg)
    txt(s, 7.8, cy + 0.62, 4.0, 0.4, t2, size=13.5, color=INK)
    if i < 2:
        txt(s, 9.5, cy + 1.16, 0.6, 0.45, "▼", size=16, bold=True, color=MUTE, align=PP_ALIGN.CENTER)
    cy += 1.55

# ============================================================ SLIDE 3 — APPROACH LADDER
s = slide(WHITE)
txt(s, 0.7, 0.5, 12, 0.9, "Our approach: a ladder from do-nothing to optimal",
    size=32, bold=True, color=NAVY)
cards = [
    ("Baseline A", "Default assignment", "Do nothing — every order stays at its default DC.", "$83.99M", "net value", MUTE, RGBColor(0xF4,0xF5,0xF7)),
    ("Baseline B", "Greedy heuristic", "Divert each order to the best feasible alternate DC.", "+$220,636", "17 diverts", GREEN, RGBColor(0xEC,0xFD,0xF5)),
    ("Exact MILP", "Binary optimization", "Solve all diverts at once; optimal for the documented surrogate (CBC).", "+$242,150", "in 0.012s", BLUE, RGBColor(0xEE,0xF4,0xFF)),
    ("Quantum", "QUBO · QAOA · annealing", "Same problem re-encoded for quantum hardware.", "100%", "of optimum (subset)", PURPLE, RGBColor(0xF4,0xEC,0xFE)),
]
cw = 2.86; gap = 0.28; x0 = 0.6; top = 1.9; ch = 4.4
for i, (name, sub, desc, big, lbl, col, tint) in enumerate(cards):
    x = x0 + i * (cw + gap)
    card(s, x, top, cw, ch, fill=tint)  # subtle color-coded tint (no edge stripe)
    txt(s, x + 0.2, top + 0.28, cw - 0.4, 0.5, name, size=20, bold=True, color=NAVY)
    txt(s, x + 0.2, top + 0.78, cw - 0.4, 0.4, sub, size=12.5, bold=True, color=col)
    txt(s, x + 0.2, top + 1.25, cw - 0.4, 1.5, desc, size=13, color=INK, spacing=1.05)
    txt(s, x + 0.2, top + 2.95, cw - 0.4, 0.6, big, size=25, bold=True, color=col, align=PP_ALIGN.CENTER)
    txt(s, x + 0.2, top + 3.6, cw - 0.4, 0.4, lbl, size=12, color=MUTE, align=PP_ALIGN.CENTER)
txt(s, 0.7, 6.55, 12, 0.5,
    "Each rung is scored by one shared function — so every method is directly comparable.",
    size=14, italic=True, color=MUTE)

# ============================================================ SLIDE 4 — FORMULATION
s = slide(WHITE)
txt(s, 0.7, 0.5, 12, 0.9, "Formulation: a binary divert-decision model",
    size=32, bold=True, color=NAVY)
txt(s, 0.7, 1.55, 7.3, 0.5, "Decision variable", size=17, bold=True, color=BLUE)
txt(s, 0.7, 2.0, 7.3, 0.6, "y[o, d] = 1  if focus order o is diverted to alternate DC d  (0 = stay at default)",
    size=15, color=INK)
txt(s, 0.7, 2.75, 7.3, 0.5, "Objective", size=17, bold=True, color=BLUE)
txt(s, 0.7, 3.2, 7.3, 0.6, "maximize   Σ base[o]  +  Σ gain[o,d] · y[o,d]",
    size=15, bold=True, color=INK)
txt(s, 0.7, 3.7, 7.3, 0.5, "(constant = Baseline A;  the model optimizes the added divert gain)",
    size=12.5, italic=True, color=MUTE)
txt(s, 0.7, 4.35, 7.3, 0.5, "Constraints", size=17, bold=True, color=BLUE)
bullets(s, 0.7, 4.8, 7.3, 2.0, [
    ("One DC per order:  ", "Σ_d y[o,d] ≤ 1"),
    ("Inventory:  ", "Σ f[o,d,s] · y[o,d] ≤ available[d,s]"),
    ("Dock capacity:  ", "Σ_o y[o,d] ≤ dock[d]"),
], size=15, gap=7)
# right callout stack
card(s, 8.5, 1.7, 4.2, 1.5, fill=ICE)
txt(s, 8.5, 1.9, 4.2, 0.7, "46", size=44, bold=True, color=BLUE, align=PP_ALIGN.CENTER)
txt(s, 8.5, 2.7, 4.2, 0.4, "binary variables · 23 orders", size=13, color=INK, align=PP_ALIGN.CENTER)
card(s, 8.5, 3.4, 4.2, 1.5, fill=RGBColor(0xD1,0xFA,0xE5))
txt(s, 8.5, 3.6, 4.2, 0.7, "0.012s", size=40, bold=True, color=GREEN, align=PP_ALIGN.CENTER)
txt(s, 8.5, 4.35, 4.2, 0.4, "optimal for the documented surrogate (OR-Tools/CBC)", size=13, color=INK, align=PP_ALIGN.CENTER)
card(s, 8.5, 5.1, 4.2, 1.4, fill=LIGHT)
txt(s, 8.7, 5.28, 3.8, 1.1,
    "Modeled as an increment over Baseline A → the optimum can never be worse than doing nothing.",
    size=13.5, color=INK, anchor=MSO_ANCHOR.MIDDLE)

# ============================================================ SLIDE 5 — RESULTS
s = slide(WHITE)
txt(s, 0.7, 0.5, 12, 0.9, "Results: the greedy heuristic leaves 8.9% on the table",
    size=30, bold=True, color=NAVY)
pic(s, os.path.join(FIG, "fig1_net_value_gain.png"), 6.7, 1.7, 5.9, 3.63)
# left stat callouts
stat(s, 0.7, 1.9, 5.3, "+$242,150", "surrogate-optimal divert value", num_color=BLUE, num_size=38)
stat(s, 0.7, 3.4, 2.55, "91%", "captured by greedy", num_color=GREEN, num_size=38)
stat(s, 3.45, 3.4, 2.55, "17", "orders diverted", num_color=NAVY, num_size=38)
bullets(s, 0.7, 4.9, 5.7, 2.0, [
    "Greedy and MILP both pick 17 diverts — but the MILP picks a better combination.",
    "Same fill, lower shipping, higher net value — found in milliseconds.",
], size=14, gap=8)
txt(s, 6.7, 5.45, 5.9, 0.5, "Net-value gain over Baseline A, by method",
    size=12.5, italic=True, color=MUTE, align=PP_ALIGN.CENTER)

# ============================================================ SLIDE 6 — QUANTUM
s = slide(WHITE)
txt(s, 0.7, 0.5, 12, 0.9, "Quantum: reduced encoding — no advantage demonstrated",
    size=30, bold=True, color=NAVY)
pic(s, os.path.join(FIG, "fig4_quantum_runtime.png"), 6.6, 1.75, 6.1, 3.14)
bullets(s, 0.7, 1.85, 5.7, 4.5, [
    ("Faithful encoding. ", "The reduced QUBO ground state matches an exact OR-Tools solution of the same subset."),
    ("QAOA works — slowly. ", "It reaches the reduced-subset optimum; the reported single-run runtime is much slower than classical."),
    ("No advantage at this scale. ", "Classical solves in milliseconds; there is no runtime to beat."),
    ("Scaling is the wall. ", "An illustrative scaling projection reaches hundreds of qubits → decomposition or batching is required."),
], size=15, gap=11)
txt(s, 6.6, 4.95, 6.1, 0.5, "9-qubit reduced subset: same optimum, different runtime (log scale)",
    size=12.5, italic=True, color=MUTE, align=PP_ALIGN.CENTER)
card(s, 6.6, 5.7, 6.1, 1.1, fill=RGBColor(0xF3,0xE8,0xFF))
txt(s, 6.85, 5.85, 5.6, 0.85,
    "Deliverable value = a correct, hardware-portable formulation, not a speedup.",
    size=14.5, bold=True, color=PURPLE, anchor=MSO_ANCHOR.MIDDLE)

# ============================================================ SLIDE 7 — IMPACT + CLOSE
s = slide(NAVY)
txt(s, 0.7, 0.55, 12, 0.9, "The payoff, and where we go next",
    size=32, bold=True, color=WHITE)
# impact stats
for i, (n, lb, col) in enumerate([("17", "recommended diverts", RGBColor(0xCA,0xDC,0xFC)),
                                   ("+$242K", "net benefit", RGBColor(0x6E,0xE7,0xB7)),
                                   ("5,852", "extra cases served", RGBColor(0xCA,0xDC,0xFC)),
                                   ("98.99%", "fill rate (COF)", RGBColor(0x6E,0xE7,0xB7))]):
    x = 0.7 + i * 3.05
    txt(s, x, 1.7, 2.9, 0.8, n, size=40, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
    txt(s, x, 2.55, 2.9, 0.4, lb, size=13, color=col, align=PP_ALIGN.CENTER)
txt(s, 0.7, 3.5, 12, 0.5, "Biggest single win", size=16, bold=True, color=RGBColor(0x6E,0xE7,0xB7))
txt(s, 0.7, 3.95, 12, 0.5,
    "Largest opportunity — 27% fillable at the default DC → 100% at an alternate DC = $138,803 net benefit.",
    size=16, color=WHITE)
txt(s, 0.7, 4.9, 12, 0.5, "Future work", size=16, bold=True, color=RGBColor(0xCA,0xDC,0xFC))
bullets(s, 0.7, 5.35, 12, 1.6, [
    "Time-phased inventory · explicit penalty/fine modeling · exact-cover vs LP comparison.",
    "Demand & inventory uncertainty for robust recommendations.",
    "Decomposition and batching to push the quantum-inspired track toward the full instance.",
], size=14.5, gap=6, color=WHITE, mcolor=RGBColor(0x6E,0xE7,0xB7))

prs.save(OUT)
print("wrote", OUT, "|", len(prs.slides.__iter__.__self__._sldIdLst), "slides")
