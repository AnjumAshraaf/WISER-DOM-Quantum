#!/usr/bin/env python3
"""Fast offline validation of committed WISER DOM outputs."""

from pathlib import Path
import csv
import json
import py_compile
import sys

ROOT = Path(__file__).resolve().parents[1]
passed, warnings, failed = [], [], []


def mark(ok, msg):
    (passed if ok else failed).append(msg)


def rows(rel):
    p = ROOT / rel
    if not p.exists():
        failed.append(f"Missing file: {rel}")
        return []
    with p.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def val(row, *names):
    for name in names:
        if name in row and str(row[name]).strip():
            return str(row[name]).strip()
    raise KeyError(names)


def num(row, *names):
    return float(val(row, *names).replace(",", "").replace("$", ""))


def find(data, phrase):
    phrase = phrase.lower()
    for row in data:
        if phrase in " ".join(map(str, row.values())).lower():
            return row
    return None


print("=" * 64)
print("WISER DOM - FAST OFFLINE VALIDATION")
print("=" * 64)

score = rows("outputs/scorecard.csv")
mark(len(score) == 3, "scorecard has three approaches")
base = find(score, "baseline a")
greedy = find(score, "baseline b")
milp = find(score, "milp")
mark(base is not None, "Baseline A row exists")
mark(greedy is not None, "Greedy/Baseline B row exists")
mark(milp is not None, "MILP row exists")

try:
    if base and greedy and milp:
        bn = num(base, "net_value", "Net value")
        gn = num(greedy, "net_value", "Net value")
        mn = num(milp, "net_value", "Net value")
        mg = num(milp, "net_value_gain_vs_A", "net_gain_vs_A", "gain_vs_A")
        mark(round(mg) == 242150, "MILP gain rounds once to $242,150")
        mark(mn > gn > bn, "net value ordering is MILP > Greedy > Baseline A")
        for row in score:
            captured = num(row, "captured_revenue", "Captured revenue")
            shipping = num(row, "total_shipping_cost", "shipping_cost", "Shipping cost")
            net = num(row, "net_value", "Net value")
            mark(
                abs(captured - shipping - net) < 0.02,
                f"scorecard arithmetic holds for {val(row, 'approach', 'Approach')}",
            )
except Exception as exc:
    failed.append(f"Scorecard validation error: {exc}")

decisions = rows("outputs/milp_decisions.csv")
mark(len(decisions) == 17, "MILP file contains 17 selected diverts")
try:
    if decisions:
        ids = [
            val(r, "ld", "LoadNumber", "load", "order", "Order (Load)")
            for r in decisions
        ]
        gains = [num(r, "gain", "net_gain", "Net benefit $") for r in decisions]
        mark(len(ids) == len(set(ids)), "MILP selected orders are unique")
        mark(all(g > 0 for g in gains), "every selected MILP divert has positive gain")
        if milp:
            mg = num(milp, "net_value_gain_vs_A", "net_gain_vs_A", "gain_vs_A")
            mark(abs(sum(gains) - mg) < 0.02, "MILP gains reconcile with scorecard")
except Exception as exc:
    failed.append(f"MILP decision validation error: {exc}")

quantum = rows("outputs/quantum_subset_results.csv")
mark(len(quantum) == 3, "quantum results contain three methods")
try:
    if quantum:
        qg = [num(r, "gain", "objective") for r in quantum]
        methods = [val(r, "method", "Method") for r in quantum]
        mark(max(qg) - min(qg) < 0.01, "all reduced-subset methods return the same gain")
        mark(
            any("StatevectorSampler" in m for m in methods),
            "QAOA is labelled StatevectorSampler",
        )
        mark(
            not any("qiskit-aer" in m.lower() for m in methods),
            "old qiskit-aer QAOA label is absent",
        )
except Exception as exc:
    failed.append(f"Quantum validation error: {exc}")

planner = rows("outputs/planner_view.csv")
detail = [
    r
    for r in planner
    if "TOTAL" not in " ".join(map(str, r.values())).upper()
]
try:
    if detail:
        extra = sum(num(r, "Extra cases", "extra_cases") for r in detail)
        benefit = sum(
            num(r, "Net benefit $", "net_benefit", "gain") for r in detail
        )
        mark(len(detail) == 17, "planner contains 17 recommendation rows")
        mark(round(extra) == 5852, "planner totals 5,852 additional cases")
        if round(benefit) == 242151:
            warnings.append(
                "Rounded planner rows total $242,151; "
                "full-precision MILP gain rounds once to $242,150."
            )
except Exception as exc:
    failed.append(f"Planner validation error: {exc}")

req = (ROOT / "requirements.txt").read_text(encoding="utf-8")
mark("python-pptx" in req, "requirements include python-pptx")
mark("nbconvert" in req, "requirements include nbconvert")
mark(
    (ROOT / "docs/MODEL_SCOPE_AND_VALIDATION.md").exists(),
    "model-scope document exists",
)

for nb in [
    "notebooks/03_milp_exact.ipynb",
    "notebooks/04_qubo_quantum.ipynb",
    "notebooks/05_reporting.ipynb",
]:
    try:
        with (ROOT / nb).open("r", encoding="utf-8") as f:
            json.load(f)
        passed.append(f"valid notebook JSON: {nb}")
    except Exception as exc:
        failed.append(f"Invalid notebook JSON {nb}: {exc}")

for py in [
    "reports/build_deck.py",
    "reports/build_report.py",
    "reports/build_summary.py",
]:
    try:
        py_compile.compile(str(ROOT / py), doraise=True)
        passed.append(f"valid Python syntax: {py}")
    except Exception as exc:
        failed.append(f"Invalid Python syntax {py}: {exc}")

scan = [
    "README.md",
    "notebooks/03_milp_exact.ipynb",
    "notebooks/04_qubo_quantum.ipynb",
    "notebooks/05_reporting.ipynb",
    "reports/build_deck.py",
    "reports/build_report.py",
    "reports/build_summary.py",
]
text = "\n".join((ROOT / p).read_text(encoding="utf-8") for p in scan)
for phrase in [
    "QAOA (qiskit-aer",
    "The same problem is encoded",
    "same problem re-encoded",
    "our full set",
    "~700+",
    "~13,000",
]:
    mark(phrase not in text, f"deprecated claim absent: {phrase}")

print("\nPASSES")
for message in passed:
    print(f"  [PASS] {message}")

if warnings:
    print("\nWARNINGS")
    for message in warnings:
        print(f"  [WARN] {message}")

if failed:
    print("\nFAILURES")
    for message in failed:
        print(f"  [FAIL] {message}")

print("\n" + "-" * 64)
print(
    f"Result: {len(passed)} passed, "
    f"{len(warnings)} warning(s), "
    f"{len(failed)} failure(s)"
)
print("VALIDATION PASSED" if not failed else "VALIDATION FAILED")
sys.exit(1 if failed else 0)
