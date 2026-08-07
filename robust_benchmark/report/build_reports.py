"""
Rebuild the three DOM documents from the current results + figures:
  WISER_DOM_Technical_Report.docx   full write-up
  WISER_DOM_2page_Summary.docx      short summary
  WISER_DOM_Slide_Deck.pptx         slides
Content matches the unified two-world / five-method / Nestle-KPI implementation.
Run:  python build_reports.py
"""
import os
import pandas as pd
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from pptx import Presentation
from pptx.util import Inches as PInches, Pt as PPt
from pptx.dml.color import RGBColor as PColor
from pptx.enum.text import PP_ALIGN

HERE = os.path.dirname(os.path.abspath(__file__))
SUB = os.path.dirname(HERE)
FIG = os.path.join(SUB, "figures")
R1 = os.path.join(SUB, "case1_normal", "results")
R2 = os.path.join(SUB, "case2_disruption", "results")

NAVY, BLUE, MUTE = RGBColor(0x14, 0x1B, 0x3A), RGBColor(0x1e, 0x40, 0xaf), RGBColor(0x6B, 0x72, 0x80)

c1 = pd.read_csv(os.path.join(R1, "case1_summary.csv")).set_index("method")
c2 = pd.read_csv(os.path.join(R2, "case2_summary.csv")).set_index("method")
n1 = pd.read_csv(os.path.join(R1, "case1_nestle_summary.csv")).set_index("method")
n2 = pd.read_csv(os.path.join(R2, "case2_nestle_summary.csv")).set_index("method")
ORDER = ["Greedy", "MILP (nominal)", "Quantum-classical (nominal)",
         "DRO (exact CVaR-MILP)", "WS-DRO (quantum-classical)"]
SHORT = {"Greedy": "Greedy", "MILP (nominal)": "MILP (nominal)",
         "Quantum-classical (nominal)": "Q-classical (nominal)",
         "DRO (exact CVaR-MILP)": "DRO (exact)", "WS-DRO (quantum-classical)": "WS-DRO (Q-classical)"}


def k(v):
    return f"${v/1e3:,.0f}k"


# ============================================================ technical report
def build_report():
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Inches(8.5), Inches(11)
    for m in ("top_margin", "bottom_margin", "left_margin", "right_margin"):
        setattr(sec, m, Inches(1))
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(10.5)

    def h(t, level=1):
        p = doc.add_heading(t, level=level)
        for r in p.runs:
            r.font.color.rgb = BLUE
        return p

    def para(t, italic=False, bold=False):
        p = doc.add_paragraph(); r = p.add_run(t); r.italic, r.bold = italic, bold
        return p

    def bullet(t):
        doc.add_paragraph(t, style="List Bullet")

    def figure(fname, caption, width=6.2):
        doc.add_picture(os.path.join(FIG, fname), width=Inches(width))
        doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
        cp = doc.add_paragraph(); cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = cp.add_run(caption); r.italic = True; r.font.size = Pt(9)

    def table(headers, rows, widths):
        t = doc.add_table(rows=1, cols=len(headers)); t.style = "Light Grid Accent 1"
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        for j, (ht, w) in enumerate(zip(headers, widths)):
            t.rows[0].cells[j].width = Inches(w)
            run = t.rows[0].cells[j].paragraphs[0].add_run(ht); run.bold = True; run.font.size = Pt(9)
        for row in rows:
            cells = t.add_row().cells
            for j, (val, w) in enumerate(zip(row, widths)):
                cells[j].width = Inches(w)
                cells[j].paragraphs[0].add_run(str(val)).font.size = Pt(9)

    # title
    tp = doc.add_paragraph(); tp.alignment = WD_ALIGN_PARAGRAPH.LEFT
    r = tp.add_run("Distributed Order Management: a robust and quantum-classical benchmark")
    r.bold = True; r.font.size = Pt(19); r.font.color.rgb = NAVY
    para("WISER x Nestle Global Quantum + AI Challenge 2026", italic=True)

    h("The problem")
    para("Nestle ships each customer order from a default distribution center. When that center "
         "cannot fill the order, the order can be diverted to another center that holds the stock. "
         "A divert recovers revenue that would otherwise be lost, but it adds shipping cost and uses "
         "capacity elsewhere. The task is to choose which orders to divert so that orders stay filled "
         "at a low total cost. We use the anonymized data pack from the challenge: orders, inventory, "
         "shipping costs, and dock capacity.")
    para("The decision is hard for two reasons. It is combinatorial, because each order can go to one "
         "of several centers, and the inputs are uncertain, because inventory records drift and demand "
         "moves between the time we plan and the time we ship. We address both.")

    h("Instance and model")
    para("Every method runs on one shared instance so the comparison is head to head. The instance is "
         "the 20 highest-revenue focus orders, which gives 100 binary variables. We cap it at 20 orders "
         "for a specific reason: the exact distributionally robust MILP is only tractable at about this "
         "size, and we wanted the exact solver in the comparison rather than a heuristic stand-in.")
    para("The model has two stages. First-stage binaries pick one center per order. A second-stage "
         "transportation LP then fills demand from whatever inventory the realized scenario provides. "
         "Cost is the shipping on the opened arcs plus the revenue lost on unfilled demand.")
    para("We compare five methods. They all train on the same belief sample, so this is a standard "
         "sample-average versus distributionally robust test and the nominal baseline is not handicapped.")
    table(["Method", "Type", "Objective it fits"],
          [["Greedy", "heuristic, non-robust", "expected cost (one myopic pass)"],
           ["MILP (nominal)", "exact, non-robust", "expected cost"],
           ["Quantum-classical (nominal)", "QUBO/QAOA-refined, non-robust", "expected cost"],
           ["DRO (exact CVaR-MILP)", "classical, robust", "CVaR of cost"],
           ["WS-DRO (quantum-classical)", "Wasserstein CVaR-DRO + QUBO/QAOA refiner, robust", "CVaR + Wasserstein ball"]],
          [2.1, 2.6, 1.8])
    para("Each method produces one plan. We score that plan out of sample on two worlds and average "
         "over three seeds. Case 1 is a calm world, where inventory and demand arrive near the sample. "
         "Case 2 is a disrupted world, with inventory at 62 percent and demand at 112 percent of normal. "
         "The four cost KPIs are the worst-case cost (CVaR at the 20 percent tail), the mean cost, the "
         "fill rate, and the shipping spend.")

    h("Results: cost and robustness")
    para("Case 1, calm world. The five methods land close together. On cost, worst-case cost, and fill "
         "they sit inside the seed-to-seed spread. Where they separate is shipping: the robust plans "
         "divert more orders and spend about 20 to 30 percent more on freight. In a calm world that "
         "spend buys little you can measure, so the plain MILP is the sensible choice here.")
    figure("case1_normal.png", "Case 1 (calm). Four cost KPIs for the five methods, three seeds each. "
           "The robust methods differ mainly in higher shipping.")
    table(["Method", "CVaR", "Mean cost", "Fill", "Shipping", "Fit"],
          [[SHORT[m], k(c1.loc[m, "cvar_mean"]), k(c1.loc[m, "cost_mean"]),
            f"{100*c1.loc[m, 'fill_mean']:.1f}%", k(c1.loc[m, "ship_mean"]), f"{c1.loc[m, 'rt_mean']:.0f}s"]
           for m in ORDER], [1.9, 0.9, 0.95, 0.7, 0.95, 0.7])
    para("Case 2, disrupted world. Now the hedging earns its keep. The robust plans' worst-case and "
         "mean cost fall about 5 percent below the non-robust plans, and fill holds up. Read as the jump "
         "from calm to disrupted, WS-DRO degrades the least: its worst-case cost rises 32 percent, "
         "against 35 to 41 percent for the non-robust plans. Among the robust methods, WS-DRO reaches "
         "the same worst-case cost as the exact DRO (724 thousand against 727 thousand) while shipping "
         "about 14 percent less and finishing in roughly a third of the time.")
    figure("case2_disruption.png", "Case 2 (disrupted). Same KPIs and methods. WS-DRO matches the "
           "exact DRO's robustness at lower shipping and faster.")
    table(["Method", "CVaR", "Mean cost", "Fill", "Shipping", "Fit"],
          [[SHORT[m], k(c2.loc[m, "cvar_mean"]), k(c2.loc[m, "cost_mean"]),
            f"{100*c2.loc[m, 'fill_mean']:.1f}%", k(c2.loc[m, "ship_mean"]), f"{c2.loc[m, 'rt_mean']:.0f}s"]
           for m in ORDER], [1.9, 0.9, 0.95, 0.7, 0.95, 0.7])

    h("Results: Nestle scorecard KPIs")
    para("The four cost KPIs above are what the methods optimize. Nestle's own output file tracks more, "
         "so we also report four of its columns, computed from the same plans without changing the "
         "optimization: the fill lift over doing nothing (COF increase), the net saving over doing "
         "nothing, the fill-rate fines, and the average shipping distance. The fine number is a proxy. "
         "We apply each order's fixed penalty when its fill falls below the order's threshold, and we "
         "leave out the per-SKU term because we do not carry SKU-level fill.")
    para("Every method beats doing nothing on fill, net value, and fines. The robust plans win three of "
         "the four columns, fill and saving and fines, by diverting more aggressively. The cost of that "
         "is distance: they ship farther. WS-DRO keeps most of the exact DRO's benefit at about 185 "
         "fewer miles, and under disruption it edges the exact DRO on net saving (171 thousand against "
         "169 thousand).")
    figure("case1_nestle.png", "Case 1 (calm), Nestle scorecard KPIs. Distance is the trade-off the "
           "robust plans make.")
    figure("case2_nestle.png", "Case 2 (disrupted), Nestle scorecard KPIs.")
    table(["Method", "COF+ c/d (pp)", "Saving c/d", "Fine c/d", "Dist (mi)"],
          [[SHORT[m], f"{100*n1.loc[m,'cofinc_mean']:.1f}/{100*n2.loc[m,'cofinc_mean']:.1f}",
            f"{k(n1.loc[m,'saving_mean'])}/{k(n2.loc[m,'saving_mean'])}",
            f"${n1.loc[m,'fine_mean']:.0f}/${n2.loc[m,'fine_mean']:.0f}",
            f"{n1.loc[m,'dist_mean']:.0f}"] for m in ORDER], [1.9, 1.35, 1.35, 1.2, 0.8])

    h("Where quantum helps, and where it does not")
    para("We wrote the divert decision as a QUBO and solved it with QAOA on a statevector simulator and "
         "with simulated annealing, so the pipeline runs on today's gate and annealing hardware. On this "
         "problem quantum gives no advantage in speed or quality. Every QUBO solver we tried reaches the "
         "same optimum, and the gate simulator is slower. The QUBO and QAOA sit in the pipeline as a "
         "portable interface, not as the source of any result.")
    para("Inside WS-DRO the quantum refiner is guarded. It replaces the classical plan only when it "
         "strictly lowers the true CVaR. On these instances the classical local search is already at or "
         "close to that plan, so the quantum step rarely changes it. If there is a real quantum opening "
         "in this workflow it is in two places we did not need here: amplitude estimation for the "
         "tail-risk (CVaR) calculation, which has a known quadratic speedup, and the downstream vehicle "
         "routing.")

    h("What we did not model")
    bullet("The comparison instance is 20 orders. The exact DRO does not scale much past this; the "
           "quantum-classical method keeps running when it stops.")
    bullet("This instance enforces inventory and one center per order. It does not enforce dock or "
           "throughput limits, which the full challenge data tracks. Adding them is future work.")
    bullet("The fill rate we report is a unit fill, units filled over units ordered, not Nestle's "
           "order-level or case-level COF.")
    bullet("The fine figure is a proxy of the challenge penalty schedule.")
    bullet("Results are averaged over three seeds. More seeds would tighten the intervals.")

    h("Reproducing this")
    para("run_compare.py fits all five methods and scores both worlds. make_figures.py draws the four "
         "figures from the result CSVs. The run is deterministic: a fresh run reproduces the tables to "
         "the dollar.")

    h("References")
    for ref in ["Mohajerin Esfahani, Kuhn. Data-driven distributionally robust optimization using the "
                "Wasserstein metric. Mathematical Programming, 2018.",
                "Rockafellar, Uryasev. Optimization of conditional value-at-risk. Journal of Risk, 2000.",
                "Egger, Marecek, Woerner. Warm-starting quantum optimization. Quantum, 2021.",
                "Barkoutsos et al. Improving variational quantum optimization using CVaR. Quantum, 2020.",
                "Woerner, Egger. Quantum risk analysis. npj Quantum Information, 2019."]:
        bullet(ref)

    out = os.path.join(HERE, "WISER_DOM_Technical_Report.docx")
    doc.save(out); print("wrote", out)


# ============================================================ 2-page summary
def build_summary():
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Inches(8.5), Inches(11)
    sec.top_margin = sec.bottom_margin = Inches(0.7); sec.left_margin = sec.right_margin = Inches(0.85)
    st = doc.styles["Normal"]; st.font.name = "Calibri"; st.font.size = Pt(10.5)
    st.paragraph_format.space_after = Pt(5); st.paragraph_format.line_spacing = 1.03

    def h(t):
        p = doc.add_paragraph(); p.paragraph_format.space_before = Pt(7)
        r = p.add_run(t); r.bold = True; r.font.size = Pt(13); r.font.color.rgb = BLUE

    def body(t):
        doc.add_paragraph(t)

    def figure(fname, w=6.9):
        doc.add_picture(os.path.join(FIG, fname), width=Inches(w))
        doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER

    t = doc.add_paragraph()
    r = t.add_run("Distributed Order Management: robust and quantum-classical benchmark")
    r.bold = True; r.font.size = Pt(18); r.font.color.rgb = NAVY
    sp = doc.add_paragraph(); rr = sp.add_run("WISER x Nestle Quantum + AI Challenge 2026 — two-page summary")
    rr.italic = True; rr.font.color.rgb = MUTE

    h("What we solved")
    body("When a default distribution center cannot fill an order, we decide which orders to divert to "
         "another center, so orders stay filled at a low total cost of shipping plus lost sales. We run "
         "five methods on one shared Nestle instance (20 focus orders, 100 binaries), then score each "
         "plan out of sample on a calm world and a disrupted world, over three seeds, on the same KPIs.")

    h("The five methods")
    body("Greedy, an exact nominal MILP, and a quantum-classical nominal solver are the non-robust "
         "methods; they minimize expected cost. The exact CVaR-MILP and WS-DRO are robust; they minimize "
         "the worst-case cost, and WS-DRO adds a cross-validated Wasserstein ball plus a QUBO/QAOA "
         "refiner. All five train on the same belief sample, so the comparison is fair.")

    h("Result 1: calm world (price of robustness)")
    body(f"The five methods are close on cost, worst-case cost, and fill. They differ mainly in "
         f"shipping: the robust plans divert more and spend about 20 to 30 percent more on freight "
         f"({k(c1.loc['DRO (exact CVaR-MILP)','ship_mean'])} and "
         f"{k(c1.loc['WS-DRO (quantum-classical)','ship_mean'])} against "
         f"{k(c1.loc['MILP (nominal)','ship_mean'])} for MILP). In a calm world that extra freight buys "
         f"little.")
    figure("case1_normal.png")

    h("Result 2: disrupted world (value of robustness)")
    body(f"With inventory at 62 percent and demand at 112 percent, the robust plans' worst-case and mean "
         f"cost fall about 5 percent below the non-robust plans. WS-DRO reaches the exact DRO's "
         f"worst-case cost ({k(c2.loc['WS-DRO (quantum-classical)','cvar_mean'])} against "
         f"{k(c2.loc['DRO (exact CVaR-MILP)','cvar_mean'])}) while shipping about 14 percent less and "
         f"finishing in about a third of the time. Measured as calm-to-disrupted degradation, WS-DRO is "
         f"the most resilient.")
    figure("case2_disruption.png")

    h("Nestle scorecard KPIs")
    body("Computed from the same plans without changing the optimization: every method lifts fill and "
         "net value and cuts fines versus doing nothing. The robust plans win fill, net saving, and "
         "fines by diverting more; the trade-off is longer average distance. WS-DRO keeps most of the "
         "exact DRO's benefit at about 185 fewer miles.")

    h("On quantum")
    body("The divert decision runs as a QUBO with QAOA and simulated annealing, so it is hardware ready. "
         "On this problem quantum gives no advantage: every QUBO solver reaches the same optimum, and the "
         "gate simulator is slower. The robust formulation, not the quantum layer, produces the result. "
         "The real quantum opening is amplitude estimation for the CVaR calculation and the downstream "
         "routing, neither of which was needed here.")

    h("Honest limits")
    body("The instance is 20 orders (the largest the exact DRO handles). It enforces inventory and one "
         "center per order, but not dock or throughput. Fill is a unit fill, not Nestle's COF, and the "
         "fine number is a proxy. Numbers are averaged over three seeds, and the run is deterministic.")

    out = os.path.join(HERE, "WISER_DOM_2page_Summary.docx")
    doc.save(out); print("wrote", out)


# ============================================================ slide deck
def build_deck():
    NAVY_, BLUE_, INK, MUTE_, WHITE, LIGHT = (PColor(0x14, 0x1B, 0x3A), PColor(0x25, 0x63, 0xEB),
        PColor(0x1F, 0x29, 0x37), PColor(0x6B, 0x72, 0x80), PColor(0xFF, 0xFF, 0xFF), PColor(0xF3, 0xF4, 0xF6))
    prs = Presentation(); prs.slide_width, prs.slide_height = PInches(13.333), PInches(7.5)
    BLANK = prs.slide_layouts[6]

    def slide(bg=WHITE):
        s = prs.slides.add_slide(BLANK); s.background.fill.solid()
        s.background.fill.fore_color.rgb = bg; return s

    def txt(s, l, t, w, h, text, size=16, bold=False, color=INK, align=PP_ALIGN.LEFT, italic=False):
        tb = s.shapes.add_textbox(PInches(l), PInches(t), PInches(w), PInches(h))
        tf = tb.text_frame; tf.word_wrap = True
        for i, ln in enumerate(text.split("\n")):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.alignment = align; r = p.add_run(); r.text = ln
            r.font.size = PPt(size); r.font.bold = bold; r.font.italic = italic
            r.font.color.rgb = color; r.font.name = "Calibri"
        return tb

    def bullets(s, l, t, w, h, items, size=15, gap=8):
        tb = s.shapes.add_textbox(PInches(l), PInches(t), PInches(w), PInches(h)); tf = tb.text_frame
        tf.word_wrap = True
        for i, it in enumerate(items):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.space_after = PPt(gap); p.line_spacing = 1.05
            rm = p.add_run(); rm.text = "•  "; rm.font.size = PPt(size); rm.font.bold = True
            rm.font.color.rgb = BLUE_; rm.font.name = "Calibri"
            r = p.add_run(); r.text = it; r.font.size = PPt(size); r.font.color.rgb = INK
            r.font.name = "Calibri"

    from pptx.enum.shapes import MSO_SHAPE
    M = MSO_SHAPE
    # ---- new palette: deep indigo base, indigo/cyan/amber/emerald/rose accents ----
    DEEP, DEEP2 = PColor(0x0E, 0x14, 0x30), PColor(0x1B, 0x26, 0x50)
    PAPER, CARD, HAIR = PColor(0xF8, 0xFA, 0xFC), PColor(0xFF, 0xFF, 0xFF), PColor(0xE2, 0xE8, 0xF0)
    INKX, MUTEX = PColor(0x0F, 0x17, 0x2A), PColor(0x64, 0x74, 0x8B)
    PRIMARY, CYAN, AMBER, EMERALD, ROSE = (PColor(0x4F, 0x46, 0xE5), PColor(0x06, 0xB6, 0xD4),
        PColor(0xF5, 0x9E, 0x0B), PColor(0x10, 0xB9, 0x81), PColor(0xF4, 0x3F, 0x5E))
    LIGHTB = PColor(0xC7, 0xD2, 0xFE)
    WHITEX = PColor(0xFF, 0xFF, 0xFF)
    # method colors stay matched to the chart bars
    GREY, MBLUE, MTEAL, MGREEN, MRED = (PColor(0x9A, 0xA3, 0xAD), PColor(0x3B, 0x6E, 0xA5),
        PColor(0x0D, 0x8F, 0x8F), PColor(0x2F, 0x9E, 0x57), PColor(0xD1, 0x49, 0x5B))
    METHODS5 = [("Greedy", GREY), ("MILP", MBLUE), ("Q-classical", MTEAL), ("DRO", MGREEN), ("WS-DRO", MRED)]

    def rect(s, l, t, w, h, fill, rounded=False, line=None, rot=0, shape=None):
        shp = s.shapes.add_shape(shape or (M.ROUNDED_RECTANGLE if rounded else M.RECTANGLE),
                                 PInches(l), PInches(t), PInches(w), PInches(h))
        shp.fill.solid(); shp.fill.fore_color.rgb = fill
        shp.line.fill.background() if line is None else (setattr(shp.line, "width", PPt(1)))
        if line is not None:
            shp.line.color.rgb = line
        shp.shadow.inherit = False; shp.rotation = rot
        if rounded:
            try:
                shp.adjustments[0] = 0.10
            except Exception:
                pass
        return shp

    def pic(s, fname, l, t, w):
        s.shapes.add_picture(os.path.join(FIG, fname), PInches(l), PInches(t), width=PInches(w))

    def head(s, page, kicker, title_):
        rect(s, 0, 0, 13.333, 0.14, PRIMARY)
        rect(s, 9.0, 0, 4.333, 0.14, CYAN)
        rect(s, 0.6, 0.46, 0.28, 0.28, PRIMARY)
        txt(s, 1.0, 0.46, 10.0, 0.32, kicker.upper(), size=11, bold=True, color=PRIMARY)
        txt(s, 0.6, 0.82, 11.8, 0.7, title_, size=23, bold=True, color=INKX)
        rect(s, 0.62, 1.52, 1.0, 0.055, PRIMARY); rect(s, 1.66, 1.52, 0.4, 0.055, CYAN)
        txt(s, 0.6, 7.06, 9.0, 0.33, "WISER x Nestle DOM   |   robust + quantum-classical benchmark", size=9, color=MUTEX)
        txt(s, 11.9, 7.02, 1.0, 0.35, f"{page:02d}", size=11, bold=True, color=PRIMARY, align=PP_ALIGN.RIGHT)

    def chip(s, l, t, w, text, fill, h=0.62):
        rect(s, l, t, w, h, fill, rounded=True)
        txt(s, l, t + (h / 2 - 0.16), w, 0.4, text, size=12.5, bold=True, color=WHITEX, align=PP_ALIGN.CENTER)

    def card(s, l, t, w, h, title_, body, accent, tsize=15, bsize=12.5, center=False):
        rect(s, l, t, w, h, CARD, rounded=True, line=HAIR)
        rect(s, l, t, w, 0.13, accent)
        al = PP_ALIGN.CENTER if center else PP_ALIGN.LEFT
        pad = 0.0 if center else 0.32
        txt(s, l + pad, t + 0.28, w - 2 * pad if center else w - 0.5, 0.5, title_, size=tsize, bold=True, color=INKX, align=al)
        txt(s, l + (0.2 if center else 0.32), t + 0.82, w - (0.4 if center else 0.6), h - 0.95, body, size=bsize, color=MUTEX, align=al)

    def stat(s, l, t, w, number, label, accent):
        rect(s, l, t, w, 2.3, CARD, rounded=True, line=HAIR)
        rect(s, l, t, w, 0.13, accent)
        txt(s, l, t + 0.45, w, 0.95, number, size=44, bold=True, color=accent, align=PP_ALIGN.CENTER)
        txt(s, l + 0.2, t + 1.48, w - 0.4, 0.75, label, size=11.5, color=INKX, align=PP_ALIGN.CENTER)

    def bul(s, l, t, w, items, accent, size=16, gap=13):
        tb = s.shapes.add_textbox(PInches(l), PInches(t), PInches(w), PInches(5.0))
        tf = tb.text_frame; tf.word_wrap = True
        for i, it in enumerate(items):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.space_after = PPt(gap); p.line_spacing = 1.08
            rm = p.add_run(); rm.text = "▪  "; rm.font.size = PPt(size); rm.font.bold = True
            rm.font.color.rgb = accent; rm.font.name = "Calibri"
            r = p.add_run(); r.text = it; r.font.size = PPt(size); r.font.color.rgb = INKX; r.font.name = "Calibri"
        return tb

    def flowbox(s, l, t, w, h, title_, sub, accent):
        rect(s, l, t, w, h, CARD, rounded=True, line=HAIR)
        rect(s, l, t, w, 0.13, accent)
        txt(s, l + 0.12, t + 0.28, w - 0.24, 0.55, title_, size=13.5, bold=True, color=INKX, align=PP_ALIGN.CENTER)
        txt(s, l + 0.14, t + 0.86, w - 0.28, h - 1.0, sub, size=10.5, color=MUTEX, align=PP_ALIGN.CENTER)

    def arrow(s, l, t, color=PRIMARY, w=0.5, h=0.42):
        rect(s, l, t, w, h, color, shape=M.RIGHT_ARROW)

    # ============ 1 — title (dark, dynamic)
    s = slide(DEEP)
    rect(s, 8.8, -1.5, 7.5, 7.5, DEEP2, shape=M.PARALLELOGRAM)
    rect(s, 12.35, -0.6, 0.34, 5.4, CYAN, shape=M.PARALLELOGRAM)
    rect(s, 12.85, -0.6, 0.22, 5.4, PRIMARY, shape=M.PARALLELOGRAM)
    rect(s, 0.9, 1.55, 0.46, 0.46, AMBER, shape=M.OVAL)
    txt(s, 1.55, 1.62, 10.0, 0.4, "WISER x NESTLE GLOBAL QUANTUM + AI CHALLENGE 2026", size=12, bold=True, color=CYAN)
    txt(s, 0.9, 2.35, 11.2, 1.3, "Distributed Order Management", size=46, bold=True, color=WHITEX)
    txt(s, 0.9, 3.75, 10.8, 0.8, "A robust and quantum-classical benchmark on the Nestle data", size=20, color=LIGHTB)
    cw, gp = 2.15, 0.18
    for i, (name, col) in enumerate(METHODS5):
        chip(s, 0.9 + i * (cw + gp), 5.35, cw, name, col)
    txt(s, 0.9, 6.25, 11.0, 0.4, "five methods, two worlds, four KPIs", size=13, italic=True, color=PColor(0x93, 0xA5, 0xC6))

    # ============ 2 — the problem + divert flow diagram
    s = slide(PAPER); head(s, 2, "The problem", "Diverting orders when a center runs short")
    txt(s, 0.6, 1.75, 12.1, 0.6, "A default distribution center ships each order. When it runs short, the order "
        "can be diverted to another center that has the stock.", size=15, color=INKX)
    fb = [("Customer order", "placed against the default center", GREY),
          ("Default center", "cannot fill it (short)", ROSE),
          ("Alternate center", "has the stock", CYAN),
          ("Order filled", "revenue captured", EMERALD)]
    x = 0.5
    for i, (ti, su, ac) in enumerate(fb):
        flowbox(s, x, 2.75, 2.7, 1.55, ti, su, ac)
        if i < 3:
            arrow(s, x + 2.72, 3.33)
        x += 3.25
    txt(s, 0.6, 4.75, 12.1, 1.0, "A divert recovers revenue that would be lost, but it adds shipping and uses "
        "capacity elsewhere. Two difficulties: the choice is combinatorial, and inventory and demand are "
        "uncertain between planning and shipping. We handle both.", size=14, color=MUTEX)

    # ============ 3 — how we model it (two-stage diagram)
    s = slide(PAPER); head(s, 3, "How we model it", "A two-stage decision under uncertainty")
    stages = [("Stage 1  -  decision", "Choose one center per order.\nBinary variables.", PRIMARY),
              ("Stage 2  -  recourse", "Fill demand from the realized\ninventory. Transportation LP.", CYAN),
              ("Outcome  -  cost", "Shipping on opened arcs\n+ revenue lost on unfilled demand.", AMBER)]
    x = 0.55
    for i, (ti, su, ac) in enumerate(stages):
        flowbox(s, x, 2.7, 3.6, 1.8, ti, su, ac)
        if i < 2:
            arrow(s, x + 3.62, 3.5, color=MUTEX, w=0.55)
        x += 4.15
    txt(s, 4.25, 2.35, 3.9, 0.35, "uncertainty realizes here", size=10.5, italic=True, bold=True, color=ROSE, align=PP_ALIGN.CENTER)
    card(s, 0.55, 4.85, 12.15, 1.5, "Non-robust vs robust",
         "Non-robust methods minimize the expected cost over the belief sample. Robust methods minimize the "
         "worst-case cost (CVaR of the tail); WS-DRO widens that with a cross-validated Wasserstein ball so it "
         "generalizes to worlds worse than the sample.", PRIMARY, tsize=14, bsize=12.5)

    # ============ 4 — five methods, two worlds
    s = slide(PAPER); head(s, 4, "Approach", "One instance, five methods, two worlds")
    cw3 = 2.28
    for i, (name, col) in enumerate(METHODS5):
        chip(s, 0.6 + i * (cw3 + 0.12), 1.6, cw3, name, col)
    rect(s, 0.6, 2.34, 7.2, 0.05, MUTEX); rect(s, 8.05, 2.34, 4.65, 0.05, MGREEN)
    txt(s, 0.6, 2.4, 7.2, 0.35, "non-robust  -  minimize expected cost", size=11.5, bold=True, color=MUTEX)
    txt(s, 8.05, 2.4, 4.65, 0.35, "robust  -  minimize worst-case CVaR", size=11.5, bold=True, color=MGREEN, align=PP_ALIGN.RIGHT)
    card(s, 0.6, 3.0, 5.95, 1.95, "Case 1  -  Normal (calm)",
         "Inventory and demand near the forecast. Shows the price of robustness.", MBLUE)
    card(s, 6.75, 3.0, 5.95, 1.95, "Case 2  -  Disruption",
         "Inventory x0.62, demand x1.12. Shows the value of robustness.", MRED)
    txt(s, 0.6, 5.35, 12.1, 1.0, "All five methods train on the same belief sample, so this is a fair "
        "sample-average vs distributionally-robust test. Each plan is scored out of sample on both worlds, over "
        "three seeds, on the same four KPIs. Chip colors match the chart bars on the next slides.", size=13, color=INKX)

    # ============ 5 — results dashboard
    s = slide(PAPER); head(s, 5, "Results at a glance", "What the benchmark shows")
    sw, sg = 2.86, 0.24
    stats = [("~0%", "calm-world gap between methods on cost, worst-case cost and fill", AMBER),
             ("-5%", "robust cost and worst-case cost under disruption vs non-robust", EMERALD),
             ("3x", "WS-DRO faster than the exact DRO (64s vs 195s)", PRIMARY),
             ("-14%", "WS-DRO shipping vs the exact DRO, at the same robustness", ROSE)]
    for i, (num, lab, ac) in enumerate(stats):
        stat(s, 0.6 + i * (sw + sg), 1.65, sw, num, lab, ac)
    card(s, 0.6, 4.3, 12.1, 0.95, "Most resilient under disruption",
         "From calm to disruption WS-DRO's worst-case cost rises 32 percent, the least of any method "
         "(non-robust plans rise 35 to 41 percent).", EMERALD, tsize=13.5, bsize=12)
    card(s, 0.6, 5.45, 12.1, 1.0, "On quantum",
         "No speedup on the assignment itself. The robust formulation drives the result; QUBO and QAOA are "
         "the portable, hardware-ready interface.", PRIMARY, tsize=13.5, bsize=12)

    # ============ 6-9 — figures
    def figslide(page, kicker, title_, img, caption):
        s = slide(PAPER); head(s, page, kicker, title_)
        pic(s, img, 0.45, 1.62, 12.45)
        txt(s, 0.6, 6.4, 12.1, 0.55, caption, size=12, color=MUTEX)
    figslide(6, "Case 1  -  Normal", "The price of robustness", "case1_normal.png",
             "The five methods tie on cost, worst-case cost and fill. They differ mainly in shipping: the robust "
             "plans divert more and spend 20 to 30 percent more on freight.")
    figslide(7, "Case 2  -  Disruption", "The value of robustness", "case2_disruption.png",
             "Robust worst-case and mean cost fall about 5 percent and fill holds up. WS-DRO matches the exact "
             "DRO at about 14 percent less shipping and a third of the time.")
    figslide(8, "Nestle scorecard", "Case 1 (calm): service, value, fines, distance", "case1_nestle.png",
             "Every method beats do-nothing on fill, net value and fines. The robust plans win service, saving and "
             "fines by diverting more; the trade-off is longer average distance.")
    figslide(9, "Nestle scorecard", "Case 2 (disruption): service, value, fines, distance", "case2_nestle.png",
             "The same pattern holds under stress: the robust plans keep the biggest fill lift and net saving and "
             "the lowest fines, again trading longer distance.")

    # ============ 10 — quantum
    s = slide(PAPER); head(s, 10, "Quantum", "Where it helps, and where it does not")
    bul(s, 0.62, 1.7, 12.1, [
        "The divert decision runs as a QUBO, solved with QAOA on a simulator and with simulated annealing, so it is hardware ready.",
        "On this problem quantum gives no advantage: every QUBO solver reaches the same optimum, and the gate simulator is slower.",
        "The robust formulation produces the result, not the quantum layer.",
    ], PRIMARY, size=15, gap=12)
    card(s, 0.62, 5.05, 12.1, 1.45, "The real quantum opening",
         "Amplitude estimation for the tail-risk (CVaR) calculation, which has a known quadratic speedup, and the "
         "downstream vehicle routing. Neither was needed at this scale.", CYAN, tsize=14, bsize=12.5)

    # ============ 11 — limits
    s = slide(PAPER); head(s, 11, "Honest limits", "What we did not model")
    bul(s, 0.62, 1.7, 12.1, [
        "The comparison instance is 20 orders, the largest at which the exact DRO is tractable; WS-DRO keeps running when it stops.",
        "Inventory and one-center-per-order are enforced; dock and throughput limits (which the full data tracks) are not.",
        "The fill rate is a unit fill, not Nestle's order-level or case-level COF.",
        "The fill-penalty (fine) number is a proxy of the challenge schedule.",
        "Results average three seeds; more seeds would tighten the intervals. The run is deterministic.",
    ], ROSE, size=15, gap=14)

    # ============ 12 — takeaways (dark closing)
    s = slide(DEEP)
    rect(s, -1.2, 4.4, 7.5, 4.5, DEEP2, shape=M.PARALLELOGRAM)
    rect(s, 12.35, -0.6, 0.34, 5.6, CYAN, shape=M.PARALLELOGRAM)
    rect(s, 12.85, -0.6, 0.22, 5.6, PRIMARY, shape=M.PARALLELOGRAM)
    rect(s, 0.9, 0.85, 0.5, 0.09, CYAN)
    txt(s, 0.9, 1.0, 11.0, 0.8, "Takeaways", size=32, bold=True, color=WHITEX)
    pairs = [("Robustness is cheap when calm", "and pays about 5 percent when the world breaks.", EMERALD),
             ("WS-DRO matches the exact DRO", "at lower shipping and about 3x the speed, and scales past it.", CYAN),
             ("The win is the robust formulation", "not the quantum layer, which we report plainly.", AMBER)]
    for i, (lead, rest, ac) in enumerate(pairs):
        y = 2.35 + i * 1.2
        rect(s, 0.9, y + 0.05, 0.14, 0.82, ac)
        txt(s, 1.25, y, 11.0, 0.5, lead, size=20, bold=True, color=WHITEX)
        txt(s, 1.25, y + 0.52, 11.0, 0.5, rest, size=16, color=LIGHTB)
    txt(s, 0.9, 6.65, 11.6, 0.5, "Team repo: AnjumAshraaf/WISER-DOM-Quantum      run_compare.py reproduces every number",
        size=12, color=PColor(0x93, 0xA5, 0xC6))

    out = os.path.join(HERE, "WISER_DOM_Slide_Deck.pptx")
    prs.save(out); print("wrote", out)


if __name__ == "__main__":
    build_report(); build_summary(); build_deck(); print("done")
