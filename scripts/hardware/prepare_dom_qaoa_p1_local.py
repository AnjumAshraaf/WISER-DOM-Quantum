#!/usr/bin/env python3
"""Prepare a deterministic p=1 QAOA circuit for the reduced DOM QUBO.

This is a local simulation only. It does not contact IBM Quantum.
It reads the committed six-row reduced subset, removes identifiers from all
saved metadata, solves the formulation exactly, runs three seeded QAOA starts,
and saves the best fixed-parameter circuit for hardware transpilation.
"""

from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sys
import time

import numpy as np
import pandas as pd
import qiskit
import qiskit_algorithms
import qiskit_optimization
from qiskit import qpy
from qiskit.primitives import StatevectorSampler
from qiskit_algorithms import QAOA, NumPyMinimumEigensolver
from qiskit_algorithms.optimizers import COBYLA
from qiskit_algorithms.utils import algorithm_globals
from qiskit_optimization import QuadraticProgram
from qiskit_optimization.algorithms import MinimumEigenOptimizer
from qiskit_optimization.converters import QuadraticProgramToQubo

ROOT = Path(__file__).resolve().parents[1]
SUBSET_CSV = ROOT / "outputs" / "quantum_subset.csv"
PUBLIC_DIR = ROOT / "hardware_results"
PRIVATE_DIR = PUBLIC_DIR / "private"
PUBLIC_DIR.mkdir(parents=True, exist_ok=True)
PRIVATE_DIR.mkdir(parents=True, exist_ok=True)

SEED = 42
REPS = 1
MAXITER = 80
SAMPLER_SHOTS = 4096


def evaluate(subset: pd.DataFrame, caps: dict[str, int], solution: dict[str, float]):
    picked = [i for i in subset.index if solution.get(f"y{i}", 0.0) > 0.5]
    gain = float(subset.loc[picked, "gain"].sum()) if picked else 0.0
    feasible = all(
        int((subset.loc[picked, "group"] == group).sum()) <= cap
        for group, cap in caps.items()
    )
    return gain, feasible, picked


def main() -> None:
    if not SUBSET_CSV.exists():
        raise FileNotFoundError(f"Missing reduced subset: {SUBSET_CSV}")

    raw = pd.read_csv(SUBSET_CSV)
    required = {"dc", "gain"}
    missing = required.difference(raw.columns)
    if missing:
        raise ValueError(f"Reduced subset is missing columns: {sorted(missing)}")
    if len(raw) != 6:
        raise ValueError(f"Expected six reduced options, found {len(raw)}")

    dc_values = sorted(raw["dc"].unique().tolist())
    group_map = {
        dc: f"group_{chr(ord('A') + i)}"
        for i, dc in enumerate(dc_values)
    }
    subset = pd.DataFrame({
        "gain": raw["gain"].astype(float),
        "group": raw["dc"].map(group_map),
    })
    caps = {
        group: max(1, int(count) - 1)
        for group, count in subset["group"].value_counts().items()
    }

    qp = QuadraticProgram("dom_divert_subset_p1")
    for i in subset.index:
        qp.binary_var(f"y{i}")
    qp.maximize(
        linear={f"y{i}": float(subset.loc[i, "gain"]) for i in subset.index}
    )
    for group, cap in caps.items():
        members = {
            f"y{i}": 1
            for i in subset.index[subset["group"] == group]
        }
        if len(members) > cap:
            qp.linear_constraint(
                linear=members,
                sense="<=",
                rhs=cap,
                name=f"dock_{group}",
            )

    qubo = QuadraticProgramToQubo().convert(qp)
    variable_names = [var.name for var in qubo.variables]
    n_qubits = qubo.get_num_vars()

    print("=" * 72)
    print("WISER DOM - LOCAL p=1 QAOA PREPARATION")
    print("=" * 72)
    print(f"Option variables: {len(subset)}")
    print(f"Capacity constraints: {len(qp.linear_constraints)}")
    print(f"Total QUBO variables/qubits: {n_qubits}")
    print(f"Anonymous caps: {caps}")

    exact_result = MinimumEigenOptimizer(
        NumPyMinimumEigensolver()
    ).solve(qp)
    exact_gain, exact_feasible, exact_picks = evaluate(
        subset, caps, exact_result.variables_dict
    )
    if not exact_feasible:
        raise RuntimeError("Exact solution is unexpectedly infeasible.")

    print(f"Exact reduced-subset gain: ${exact_gain:,.6f}")
    print(f"Exact selected option indices: {exact_picks}")

    algorithm_globals.random_seed = SEED
    rng = np.random.default_rng(SEED)
    initial_points = [
        np.array([0.10, 0.10], dtype=float),
        np.array([0.50, 0.50], dtype=float),
        rng.uniform(-np.pi, np.pi, size=2),
    ]

    runs = []
    best_rank = None
    best_result = None
    best_record = None

    for run_index, initial_point in enumerate(initial_points, start=1):
        sampler = StatevectorSampler(
            default_shots=SAMPLER_SHOTS,
            seed=SEED + run_index,
        )
        qaoa = QAOA(
            sampler=sampler,
            optimizer=COBYLA(maxiter=MAXITER),
            reps=REPS,
            initial_point=initial_point,
        )

        started = time.perf_counter()
        result = MinimumEigenOptimizer(qaoa).solve(qp)
        elapsed = time.perf_counter() - started

        gain, feasible, picks = evaluate(subset, caps, result.variables_dict)
        underlying = result.min_eigen_solver_result
        optimal_point = [float(x) for x in underlying.optimal_point]

        record = {
            "run": run_index,
            "initial_point": [float(x) for x in initial_point],
            "gain": gain,
            "feasible": bool(feasible),
            "selected_option_indices": [int(i) for i in picks],
            "selected_count": len(picks),
            "runtime_seconds": elapsed,
            "optimal_value": float(np.real(underlying.optimal_value)),
            "optimal_point": optimal_point,
            "cost_function_evals": int(underlying.cost_function_evals),
        }
        runs.append(record)

        print(
            f"Run {run_index}: gain=${gain:,.6f}, feasible={feasible}, "
            f"selected={picks}, evals={record['cost_function_evals']}, "
            f"time={elapsed:.2f}s"
        )

        rank = (
            1 if feasible else 0,
            gain,
            -float(np.real(underlying.optimal_value)),
        )
        if best_rank is None or rank > best_rank:
            best_rank = rank
            best_result = result
            best_record = record

    if best_result is None or best_record is None:
        raise RuntimeError("No p=1 QAOA run completed.")

    underlying = best_result.min_eigen_solver_result
    if underlying.optimal_circuit is None or underlying.optimal_parameters is None:
        raise RuntimeError("QAOA did not return a circuit and optimal parameters.")

    bound = underlying.optimal_circuit.assign_parameters(
        underlying.optimal_parameters,
        inplace=False,
    )
    if bound.num_parameters:
        raise RuntimeError(f"Bound circuit still has {bound.num_parameters} parameters.")
    if bound.num_qubits != n_qubits:
        raise RuntimeError(
            f"Bound circuit uses {bound.num_qubits} qubits, expected {n_qubits}."
        )

    qpy_path = PRIVATE_DIR / "dom_qaoa_p1_bound_circuit.qpy"
    with qpy_path.open("wb") as handle:
        qpy.dump(bound, handle)

    fingerprint_basis = {
        "option_gains": [float(x) for x in subset["gain"]],
        "anonymous_groups": subset["group"].tolist(),
        "anonymous_caps": caps,
        "qubo_variable_names": variable_names,
    }
    fingerprint = sha256(
        json.dumps(
            fingerprint_basis,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()

    created = datetime.now(timezone.utc).isoformat()
    private_payload = {
        "schema_version": 1,
        "created_utc": created,
        "seed": SEED,
        "reps": REPS,
        "maxiter": MAXITER,
        "statevector_sampler_shots": SAMPLER_SHOTS,
        "option_count": len(subset),
        "capacity_constraint_count": len(qp.linear_constraints),
        "slack_variable_count": n_qubits - len(subset),
        "qubo_variable_count": n_qubits,
        "qubo_variable_names": variable_names,
        "option_gains": [float(x) for x in subset["gain"]],
        "anonymous_groups": subset["group"].tolist(),
        "anonymous_caps": caps,
        "exact_gain": exact_gain,
        "exact_selected_option_indices": [int(i) for i in exact_picks],
        "best_local_qaoa_run": best_record,
        "all_local_qaoa_runs": runs,
        "problem_fingerprint_sha256": fingerprint,
        "bound_circuit_qpy": str(qpy_path.relative_to(ROOT)),
        "versions": {
            "qiskit": qiskit.__version__,
            "qiskit_algorithms": qiskit_algorithms.__version__,
            "qiskit_optimization": qiskit_optimization.__version__,
        },
    }
    private_path = PRIVATE_DIR / "dom_qaoa_p1_local_preparation_private.json"
    private_path.write_text(json.dumps(private_payload, indent=2), encoding="utf-8")

    public_payload = {
        "experiment": "Local p=1 preparation for real-hardware evaluation of the reduced DOM QUBO",
        "created_utc": created,
        "backend_type": "Qiskit StatevectorSampler (classical ideal simulation)",
        "seed": SEED,
        "qaoa_reps": REPS,
        "cobyla_maxiter": MAXITER,
        "statevector_sampler_shots": SAMPLER_SHOTS,
        "option_variables": len(subset),
        "capacity_constraints": len(qp.linear_constraints),
        "slack_variables": n_qubits - len(subset),
        "total_qubits": n_qubits,
        "exact_gain": exact_gain,
        "exact_selected_count": len(exact_picks),
        "best_local_qaoa_gain": best_record["gain"],
        "best_local_qaoa_feasible": best_record["feasible"],
        "best_local_qaoa_selected_count": best_record["selected_count"],
        "best_local_qaoa_pct_of_exact": (
            best_record["gain"] / exact_gain if exact_gain else None
        ),
        "best_local_qaoa_optimal_point": best_record["optimal_point"],
        "local_multistart_runs": len(runs),
        "problem_fingerprint_sha256": fingerprint,
        "contains_order_or_dc_identifiers": False,
        "note": (
            "Reduced six-option surrogate with illustrative capacity caps; "
            "not the full DOM model and not a hardware result."
        ),
        "versions": private_payload["versions"],
    }
    public_path = PUBLIC_DIR / "dom_qaoa_p1_local_preparation.json"
    public_path.write_text(json.dumps(public_payload, indent=2), encoding="utf-8")

    print("\nBEST LOCAL p=1 QAOA RUN")
    print(f"Gain: ${best_record['gain']:,.6f}")
    print(f"Feasible: {best_record['feasible']}")
    print(f"Selected options: {best_record['selected_option_indices']}")
    print(
        "Percent of exact: "
        f"{(best_record['gain'] / exact_gain if exact_gain else 0.0):.2%}"
    )
    print(f"Fixed circuit qubits: {bound.num_qubits}")
    print(f"Fixed logical depth: {bound.depth()}")
    print(f"Problem fingerprint: {fingerprint}")
    print(f"Public summary: {public_path.relative_to(ROOT)}")
    print(f"Private QPY circuit: {qpy_path.relative_to(ROOT)}")
    print("\nLOCAL p=1 PREPARATION PASSED")


if __name__ == "__main__":
    main()
