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

    def title(s, t):
        bar = s.shapes.add_shape(1, PInches(0), PInches(0), PInches(13.333), PInches(0.12))
        bar.fill.solid(); bar.fill.fore_color.rgb = BLUE_; bar.line.fill.background()
        txt(s, 0.6, 0.35, 12.1, 0.9, t, size=26, bold=True, color=NAVY_)

    def pic(s, fname, l, t, w):
        s.shapes.add_picture(os.path.join(FIG, fname), PInches(l), PInches(t), width=PInches(w))

    # 1 title
    s = slide(NAVY_)
    txt(s, 0.9, 2.5, 11.5, 1.5, "Distributed Order Management", size=40, bold=True, color=WHITE)
    txt(s, 0.9, 3.7, 11.5, 1.0, "A robust and quantum-classical benchmark on the Nestle data",
        size=20, color=PColor(0xCB, 0xD5, 0xE1))
    txt(s, 0.9, 5.7, 11.5, 0.5, "WISER x Nestle Global Quantum + AI Challenge 2026", size=14,
        color=PColor(0x93, 0xA5, 0xC6))

    # 2 problem
    s = slide(); title(s, "The problem")
    bullets(s, 0.7, 1.5, 12.0, 4.5, [
        "When a default distribution center cannot fill an order, we can divert it to another center that holds the stock.",
        "A divert recovers revenue but adds shipping and uses capacity elsewhere.",
        "Goal: choose which orders to divert so orders stay filled at low total cost (shipping plus lost sales).",
        "Two difficulties: the choice is combinatorial, and inventory and demand are uncertain. We handle both.",
    ], size=17, gap=12)

    # 3 method
    s = slide(); title(s, "One instance, five methods, two worlds")
    bullets(s, 0.7, 1.4, 12.0, 4.8, [
        "Shared instance: 20 focus orders, 100 binaries (the largest the exact CVaR-DRO handles).",
        "Non-robust: Greedy, exact nominal MILP, quantum-classical nominal. They minimize expected cost.",
        "Robust: exact CVaR-MILP, and WS-DRO (Wasserstein CVaR-DRO with a QUBO/QAOA refiner).",
        "All five train on the same belief sample, so the comparison is fair.",
        "Score each plan out of sample on a calm world (Case 1) and a disrupted world (Case 2), over three seeds.",
    ], size=16, gap=11)

    # 4 case1
    s = slide(); title(s, "Case 1, calm world: a small price of robustness")
    pic(s, "case1_normal.png", 0.5, 1.5, 12.4)
    txt(s, 0.7, 6.5, 12.0, 0.7, "The five methods tie on cost, worst-case cost, and fill. They differ "
        "mainly in shipping: the robust plans divert more and spend 20 to 30 percent more on freight.",
        size=13, color=MUTE_)

    # 5 case2
    s = slide(); title(s, "Case 2, disrupted world: the value of robustness")
    pic(s, "case2_disruption.png", 0.5, 1.5, 12.4)
    txt(s, 0.7, 6.5, 12.0, 0.7, "Robust worst-case and mean cost fall about 5 percent. WS-DRO matches the "
        "exact DRO's robustness at about 14 percent less shipping and a third of the time.", size=13, color=MUTE_)

    # 6 nestle
    s = slide(); title(s, "Nestle scorecard KPIs (both worlds)")
    pic(s, "case1_nestle.png", 0.5, 1.35, 12.4)
    pic(s, "case2_nestle.png", 0.5, 4.25, 12.4)
    txt(s, 0.7, 6.95, 12.0, 0.5, "Robust plans win fill, net saving, and fines by diverting more; the "
        "trade-off is longer distance.", size=12.5, color=MUTE_)

    # 7 quantum
    s = slide(); title(s, "Where quantum helps, and where it does not")
    bullets(s, 0.7, 1.5, 12.0, 4.5, [
        "The divert decision runs as a QUBO with QAOA and simulated annealing, so it is hardware ready.",
        "On this problem quantum gives no advantage: every QUBO solver reaches the same optimum, and the simulator is slower.",
        "The robust formulation produces the result, not the quantum layer.",
        "The real quantum opening is amplitude estimation for the CVaR calculation, and the downstream routing.",
    ], size=17, gap=12)

    # 8 limits + takeaways
    s = slide(); title(s, "Honest limits and takeaways")
    bullets(s, 0.7, 1.4, 12.0, 3.0, [
        "Instance is 20 orders; inventory and one-center-per-order are enforced, dock and throughput are not.",
        "Fill is a unit fill, not Nestle's COF; the fine number is a proxy; results average three seeds.",
    ], size=16, gap=10)
    txt(s, 0.7, 4.2, 12.0, 0.5, "Takeaways", size=18, bold=True, color=NAVY_)
    bullets(s, 0.7, 4.8, 12.0, 2.2, [
        "Robustness costs little when calm and pays about 5 percent when the world breaks.",
        "WS-DRO matches the exact DRO at lower shipping and faster, and keeps running when the exact solver stops.",
    ], size=16, gap=10)

    out = os.path.join(HERE, "WISER_DOM_Slide_Deck.pptx")
    prs.save(out); print("wrote", out)


if __name__ == "__main__":
    build_report(); build_summary(); build_deck(); print("done")
