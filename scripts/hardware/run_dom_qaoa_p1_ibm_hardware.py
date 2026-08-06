#!/usr/bin/env python3
"""Submit the fixed p=1 reduced DOM QAOA circuit to a real IBM QPU.

This script submits ONE real IBM Quantum SamplerV2 job, waits for completion,
decodes the measured nine-bit strings, checks the original reduced capacity
constraint, and saves anonymized results.

It does not contain or print an API key, CRN, order ID, or DC ID.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

from qiskit import qpy
from qiskit_ibm_runtime import QiskitRuntimeService, SamplerV2

ROOT = Path(__file__).resolve().parents[1]
PUBLIC_DIR = ROOT / "hardware_results"
PRIVATE_DIR = PUBLIC_DIR / "private"

ISA_QPY = PRIVATE_DIR / "dom_qaoa_p1_isa_ibm_kingston.qpy"
PRIVATE_META = PRIVATE_DIR / "dom_qaoa_p1_local_preparation_private.json"
PREFLIGHT_META = PUBLIC_DIR / "dom_qaoa_p1_hardware_preflight.json"

ACCOUNT_NAME = "wiser-hardware"
BACKEND_NAME = "ibm_kingston"
SHOTS = 4096


def normalize_bits(bitstring: str, width: int) -> str:
    """Return a zero-padded bitstring without register separators."""
    clean = bitstring.replace(" ", "").replace("_", "")
    if clean.startswith("0x"):
        clean = format(int(clean, 16), f"0{width}b")
    elif clean.startswith("0b"):
        clean = clean[2:]
    if any(ch not in "01" for ch in clean):
        raise ValueError(f"Unsupported count key: {bitstring!r}")
    return clean.zfill(width)


def decode_assignment(bitstring: str, variable_names: list[str]) -> dict[str, int]:
    """Decode Qiskit counts: classical bit 0 is the rightmost displayed bit."""
    display_bits = normalize_bits(bitstring, len(variable_names))
    little_endian_bits = display_bits[::-1]
    return {
        name: int(little_endian_bits[index])
        for index, name in enumerate(variable_names)
    }


def evaluate_assignment(
    assignment: dict[str, int],
    option_gains: list[float],
    anonymous_groups: list[str],
    anonymous_caps: dict[str, int],
) -> dict[str, Any]:
    selected = [
        index
        for index in range(len(option_gains))
        if assignment.get(f"y{index}", 0) == 1
    ]
    gain = float(sum(option_gains[index] for index in selected))
    group_counts = {
        group: sum(
            1
            for index in selected
            if anonymous_groups[index] == group
        )
        for group in anonymous_caps
    }
    feasible = all(
        group_counts[group] <= int(cap)
        for group, cap in anonymous_caps.items()
    )
    return {
        "selected_option_indices": selected,
        "selected_count": len(selected),
        "gain": gain,
        "feasible": feasible,
        "anonymous_group_counts": group_counts,
    }


def main() -> None:
    for path in (ISA_QPY, PRIVATE_META, PREFLIGHT_META):
        if not path.exists():
            raise FileNotFoundError(f"Missing required file: {path}")

    with ISA_QPY.open("rb") as handle:
        circuits = qpy.load(handle)
    if len(circuits) != 1:
        raise RuntimeError(f"Expected one ISA circuit, found {len(circuits)}")
    isa_circuit = circuits[0]

    private_meta = json.loads(PRIVATE_META.read_text(encoding="utf-8"))
    preflight = json.loads(PREFLIGHT_META.read_text(encoding="utf-8"))

    variable_names = list(private_meta["qubo_variable_names"])
    option_gains = [float(value) for value in private_meta["option_gains"]]
    anonymous_groups = list(private_meta["anonymous_groups"])
    anonymous_caps = {
        str(group): int(cap)
        for group, cap in private_meta["anonymous_caps"].items()
    }
    exact_gain = float(private_meta["exact_gain"])
    exact_selected = sorted(
        int(index)
        for index in private_meta["exact_selected_option_indices"]
    )
    fingerprint = private_meta["problem_fingerprint_sha256"]

    if isa_circuit.num_clbits != len(variable_names):
        raise RuntimeError(
            f"ISA circuit has {isa_circuit.num_clbits} classical bits, "
            f"but metadata has {len(variable_names)} variables."
        )
    if preflight.get("problem_fingerprint_sha256") != fingerprint:
        raise RuntimeError("Preflight and local-preparation fingerprints differ.")
    if preflight.get("backend") != BACKEND_NAME:
        raise RuntimeError("Preflight backend does not match submission backend.")

    service = QiskitRuntimeService(name=ACCOUNT_NAME)
    backend = service.backend(BACKEND_NAME)
    status = backend.status()
    if not status.operational:
        raise RuntimeError(f"{BACKEND_NAME} is currently not operational.")

    print("=" * 72)
    print("WISER DOM — REAL IBM QPU p=1 SUBMISSION")
    print("=" * 72)
    print(f"Backend: {backend.name}")
    print(f"Pending jobs before submission: {status.pending_jobs}")
    print(f"Shots requested: {SHOTS}")
    print(f"Measured variables: {len(variable_names)}")
    print(f"ISA depth: {isa_circuit.depth()}")
    print(f"ISA nonlocal gates: {isa_circuit.num_nonlocal_gates()}")
    print(f"Problem fingerprint: {fingerprint}")
    print("Scope: reduced six-option, nine-qubit surrogate; not the full DOM model.")

    sampler = SamplerV2(
        mode=backend,
        options={
            "dynamical_decoupling": {
                "enable": True,
                "sequence_type": "XpXm",
                "scheduling_method": "alap",
            }
        },
    )

    job = sampler.run([isa_circuit], shots=SHOTS)

    print("\nREAL IBM QUANTUM JOB SUBMITTED")
    print(f"Backend: {backend.name}")
    print(f"Job ID: {job.job_id()}")
    print(f"Initial status: {job.status()}")
    print("Waiting for the real-QPU result. Do not close this terminal.")

    result = job.result()
    pub_result = result[0]

    register_names = [register.name for register in isa_circuit.cregs]
    if len(register_names) != 1:
        raise RuntimeError(
            f"Expected one classical register, found {register_names}"
        )
    register_name = register_names[0]
    bit_array = getattr(pub_result.data, register_name)
    raw_counts = bit_array.get_counts()

    counts = {
        normalize_bits(key, len(variable_names)): int(value)
        for key, value in raw_counts.items()
    }
    actual_shots = int(sum(counts.values()))
    if actual_shots <= 0:
        raise RuntimeError("Hardware result contains zero shots.")

    evaluated = []
    feasible_shots = 0
    exact_gain_shots = 0
    exact_selection_shots = 0
    weighted_gain_all = 0.0
    weighted_gain_feasible = 0.0
    best_feasible_gain = None

    for bitstring, count in counts.items():
        assignment = decode_assignment(bitstring, variable_names)
        metrics = evaluate_assignment(
            assignment,
            option_gains,
            anonymous_groups,
            anonymous_caps,
        )
        selected_sorted = sorted(metrics["selected_option_indices"])
        weighted_gain_all += metrics["gain"] * count

        if metrics["feasible"]:
            feasible_shots += count
            weighted_gain_feasible += metrics["gain"] * count
            if best_feasible_gain is None or metrics["gain"] > best_feasible_gain:
                best_feasible_gain = metrics["gain"]

        if metrics["feasible"] and abs(metrics["gain"] - exact_gain) < 0.01:
            exact_gain_shots += count
        if metrics["feasible"] and selected_sorted == exact_selected:
            exact_selection_shots += count

        evaluated.append({
            "bitstring": bitstring,
            "count": count,
            "probability": count / actual_shots,
            **metrics,
        })

    evaluated.sort(key=lambda row: (-row["count"], row["bitstring"]))

    top_overall = evaluated[0]
    feasible_rows = [row for row in evaluated if row["feasible"]]
    top_feasible = feasible_rows[0] if feasible_rows else None

    feasible_rate = feasible_shots / actual_shots
    exact_gain_rate = exact_gain_shots / actual_shots
    exact_selection_rate = exact_selection_shots / actual_shots
    mean_gain_all = weighted_gain_all / actual_shots
    mean_gain_feasible = (
        weighted_gain_feasible / feasible_shots
        if feasible_shots
        else None
    )

    completed_utc = datetime.now(timezone.utc).isoformat()
    summary = {
        "experiment": "Real IBM QPU evaluation of reduced DOM p=1 QAOA",
        "completed_utc": completed_utc,
        "submitted_to_hardware": True,
        "backend": backend.name,
        "job_id": job.job_id(),
        "runtime_program": "sampler",
        "runtime_interface": "SamplerV2 job mode",
        "shots_requested": SHOTS,
        "shots_returned": actual_shots,
        "dynamical_decoupling": {
            "enabled": True,
            "sequence_type": "XpXm",
            "scheduling_method": "alap",
        },
        "qaoa_reps": 1,
        "logical_problem_qubits": len(variable_names),
        "option_variables": len(option_gains),
        "slack_variables": len(variable_names) - len(option_gains),
        "isa_depth": int(isa_circuit.depth()),
        "isa_size": int(isa_circuit.size()),
        "isa_nonlocal_gate_count": int(isa_circuit.num_nonlocal_gates()),
        "isa_operations": {
            str(name): int(count)
            for name, count in isa_circuit.count_ops().items()
        },
        "exact_reduced_subset_gain": exact_gain,
        "exact_selected_option_indices": exact_selected,
        "feasible_shot_rate": feasible_rate,
        "exact_gain_shot_rate": exact_gain_rate,
        "exact_selection_shot_rate": exact_selection_rate,
        "mean_gain_all_shots": mean_gain_all,
        "mean_gain_conditioned_on_feasible": mean_gain_feasible,
        "best_feasible_gain_observed": best_feasible_gain,
        "top_measured_result": top_overall,
        "top_feasible_result": top_feasible,
        "top_20_results": evaluated[:20],
        "problem_fingerprint_sha256": fingerprint,
        "contains_order_or_dc_identifiers": False,
        "contains_api_key_or_crn": False,
        "interpretation_note": (
            "This is a real-QPU result for the reduced six-option, nine-qubit "
            "surrogate with illustrative capacity caps. It is not execution of "
            "the full distributed-order-management optimization model and does "
            "not demonstrate quantum advantage."
        ),
    }

    public_path = PUBLIC_DIR / "dom_qaoa_p1_ibm_hardware_result.json"
    public_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    private_result = {
        **summary,
        "all_counts": counts,
        "all_decoded_results": evaluated,
        "classical_register_name": register_name,
        "preflight_file": str(PREFLIGHT_META.relative_to(ROOT)),
        "isa_qpy_file": str(ISA_QPY.relative_to(ROOT)),
    }
    private_path = PRIVATE_DIR / "dom_qaoa_p1_ibm_hardware_result_private.json"
    private_path.write_text(
        json.dumps(private_result, indent=2),
        encoding="utf-8",
    )

    print("\nREAL-QPU RESULT")
    print(f"Shots returned: {actual_shots}")
    print(f"Distinct measured bitstrings: {len(counts)}")
    print(f"Feasible-shot rate: {feasible_rate:.2%}")
    print(f"Exact-gain shot rate: {exact_gain_rate:.2%}")
    print(f"Exact-selection shot rate: {exact_selection_rate:.2%}")
    print(f"Best feasible gain observed: ${best_feasible_gain:,.2f}")
    print(
        "Mean gain conditioned on feasible shots: "
        f"${mean_gain_feasible:,.2f}"
        if mean_gain_feasible is not None
        else "Mean gain conditioned on feasible shots: unavailable"
    )
    print(
        "Top measured result: "
        f"{top_overall['bitstring']} | count={top_overall['count']} | "
        f"feasible={top_overall['feasible']} | "
        f"gain=${top_overall['gain']:,.2f} | "
        f"selected={top_overall['selected_option_indices']}"
    )
    if top_feasible is not None:
        print(
            "Top feasible result: "
            f"{top_feasible['bitstring']} | count={top_feasible['count']} | "
            f"gain=${top_feasible['gain']:,.2f} | "
            f"selected={top_feasible['selected_option_indices']}"
        )
    print(f"Public result: {public_path.relative_to(ROOT)}")
    print(f"Private full result: {private_path.relative_to(ROOT)}")
    print("\nREAL IBM QPU EXPERIMENT COMPLETED")


if __name__ == "__main__":
    main()
