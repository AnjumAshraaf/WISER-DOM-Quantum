#!/usr/bin/env python3
"""Transpile the fixed p=1 nine-qubit reduced DOM QAOA circuit for IBM hardware.

Preflight only: this script does NOT submit a quantum job.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import time

from qiskit import qpy
from qiskit.transpiler import generate_preset_pass_manager
from qiskit_ibm_runtime import QiskitRuntimeService

ROOT = Path(__file__).resolve().parents[1]
PRIVATE_DIR = ROOT / "hardware_results" / "private"
PUBLIC_DIR = ROOT / "hardware_results"

INPUT_QPY = PRIVATE_DIR / "dom_qaoa_p1_bound_circuit.qpy"
LOCAL_JSON = PUBLIC_DIR / "dom_qaoa_p1_local_preparation.json"

ACCOUNT_NAME = "wiser-hardware"
BACKEND_NAME = "ibm_kingston"
SEED_TRANSPILER = 42
OPTIMIZATION_LEVELS = (1, 2, 3)


def ops(circuit):
    return {str(k): int(v) for k, v in circuit.count_ops().items()}


def main():
    if not INPUT_QPY.exists():
        raise FileNotFoundError(f"Missing input circuit: {INPUT_QPY}")

    with INPUT_QPY.open("rb") as handle:
        circuits = qpy.load(handle)

    if len(circuits) != 1:
        raise RuntimeError(f"Expected one circuit, found {len(circuits)}")

    logical = circuits[0]
    if logical.num_parameters:
        raise RuntimeError(
            f"Expected fixed parameters; found {logical.num_parameters} unbound"
        )

    measured = logical.copy()
    added_measurements = "measure" not in measured.count_ops()
    if added_measurements:
        measured.measure_all()

    local_meta = json.loads(LOCAL_JSON.read_text(encoding="utf-8"))

    service = QiskitRuntimeService(name=ACCOUNT_NAME)
    backend = service.backend(BACKEND_NAME)
    status = backend.status()

    print("=" * 72)
    print("WISER DOM — p=1 IBM HARDWARE TRANSPILE PREFLIGHT")
    print("=" * 72)
    print(f"Backend: {backend.name}")
    print(f"Operational: {status.operational}")
    print(f"Pending jobs: {status.pending_jobs}")
    print(f"Logical qubits: {logical.num_qubits}")
    print(f"Logical depth: {logical.depth()}")
    print(f"Logical operations: {ops(logical)}")
    print(f"Measurements added: {added_measurements}")

    runs = []
    best = None
    best_circuit = None
    best_key = None

    for level in OPTIMIZATION_LEVELS:
        started = time.perf_counter()
        pm = generate_preset_pass_manager(
            optimization_level=level,
            backend=backend,
            seed_transpiler=SEED_TRANSPILER,
        )
        isa = pm.run(measured)
        elapsed = time.perf_counter() - started

        record = {
            "optimization_level": level,
            "seed_transpiler": SEED_TRANSPILER,
            "transpile_seconds": elapsed,
            "isa_depth": int(isa.depth()),
            "isa_size": int(isa.size()),
            "isa_width": int(isa.width()),
            "isa_num_qubits": int(isa.num_qubits),
            "isa_num_clbits": int(isa.num_clbits),
            "isa_nonlocal_gate_count": int(isa.num_nonlocal_gates()),
            "isa_operations": ops(isa),
        }
        runs.append(record)

        print(
            f"Level {level}: depth={record['isa_depth']}, "
            f"nonlocal={record['isa_nonlocal_gate_count']}, "
            f"size={record['isa_size']}, "
            f"time={elapsed:.2f}s, ops={record['isa_operations']}"
        )

        key = (
            record["isa_nonlocal_gate_count"],
            record["isa_depth"],
            record["isa_size"],
        )
        if best_key is None or key < best_key:
            best_key = key
            best = record
            best_circuit = isa

    if best_circuit is None or best is None:
        raise RuntimeError("No transpiled circuit produced")

    output_qpy = PRIVATE_DIR / f"dom_qaoa_p1_isa_{BACKEND_NAME}.qpy"
    with output_qpy.open("wb") as handle:
        qpy.dump(best_circuit, handle)

    payload = {
        "experiment": "IBM hardware transpilation preflight for reduced DOM p=1 QAOA",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "submitted_to_hardware": False,
        "backend": BACKEND_NAME,
        "backend_operational_at_inspection": bool(status.operational),
        "backend_pending_jobs_at_inspection": int(status.pending_jobs),
        "backend_num_qubits": int(backend.num_qubits),
        "logical_qubits": int(logical.num_qubits),
        "logical_depth": int(logical.depth()),
        "logical_operations": ops(logical),
        "measurement_bits": int(measured.num_clbits),
        "optimization_levels_tested": list(OPTIMIZATION_LEVELS),
        "seed_transpiler": SEED_TRANSPILER,
        "transpilation_runs": runs,
        "selected_transpilation": best,
        "private_isa_qpy": str(output_qpy.relative_to(ROOT)),
        "problem_fingerprint_sha256": local_meta.get("problem_fingerprint_sha256"),
        "exact_reduced_subset_gain": local_meta.get("exact_gain"),
        "local_qaoa_gain": local_meta.get("best_local_qaoa_gain"),
        "contains_order_or_dc_identifiers": False,
        "note": (
            "Preflight only for the reduced six-option, nine-qubit p=1 surrogate. "
            "This is not the full DOM model and no QPU job was submitted."
        ),
    }

    public_json = PUBLIC_DIR / "dom_qaoa_p1_hardware_preflight.json"
    public_json.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print("\nSELECTED p=1 TRANSPILATION")
    print(json.dumps(best, indent=2))
    print(f"Private ISA circuit: {output_qpy.relative_to(ROOT)}")
    print(f"Public preflight: {public_json.relative_to(ROOT)}")
    print("\nNO HARDWARE JOB WAS SUBMITTED")
    print("p=1 TRANSPILE PREFLIGHT PASSED")


if __name__ == "__main__":
    main()
