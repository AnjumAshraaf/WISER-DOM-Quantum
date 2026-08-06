# Real IBM Quantum Hardware Experiment

## Scope

This experiment evaluates the **reduced six-option DOM QUBO surrogate** on a
physical IBM quantum processor. It is not an execution of the full distributed
order management model and it does not demonstrate quantum advantage.

The reduced formulation contains:

- 6 binary divert-option variables
- 1 illustrative capacity constraint
- 3 slack variables
- 9 total logical qubits

## Local preparation

The p=1 QAOA parameters were optimized locally with Qiskit
`StatevectorSampler`, COBYLA (`maxiter=80`), three deterministic starts, and
seed 42. All three local runs recovered the exact reduced-subset optimum:

- Exact reduced-subset gain: **$178,088**
- Local p=1 QAOA gain: **$178,088**
- Local feasibility: **true**
- Local approximation ratio: **100%**

## Hardware execution

The fixed p=1 circuit was transpiled for `ibm_kingston` at optimization level
3 and submitted through IBM Runtime `SamplerV2` in job mode.

| Item | Result |
|---|---:|
| Backend | `ibm_kingston` |
| Runtime job ID | `d9qgq6fpemts73cr8jeg` |
| Shots | 4,096 |
| Logical problem qubits | 9 |
| ISA depth | 170 |
| ISA circuit size | 476 |
| CZ gates | 100 |
| Dynamical decoupling | XpXm, ALAP |

## Hardware results

| Metric | Result |
|---|---:|
| Feasible shots | 3,903 / 4,096 (**95.29%**) |
| Exact-optimum shots | 105 / 4,096 (**2.56%**) |
| Best feasible gain observed | **$178,088** |
| Most frequent feasible gain | **$168,238.28** |
| Most frequent solution / exact optimum | **94.47%** |
| Mean gain over feasible shots | **$132,835.36** |
| Feasible-shot mean / exact optimum | **74.59%** |
| Distinct measured bitstrings | 480 |

The most frequent measured result was feasible but not optimal. The exact
reduced optimum nevertheless appeared in the hardware samples. This is
consistent with a noisy, finite-shot QAOA experiment on a circuit containing
100 two-qubit CZ gates.

## Interpretation

The experiment demonstrates that the repository's reduced nine-qubit QUBO
workflow can be:

1. constructed from the committed reduced subset,
2. solved exactly,
3. optimized locally with deterministic p=1 QAOA,
4. transpiled into the physical QPU instruction set, and
5. executed and decoded from a real IBM quantum processor.

The result should be described as a **real-hardware feasibility demonstration
for the reduced surrogate**. It should not be described as execution of the
complete DOM optimization problem, proof of production readiness, or evidence
of quantum advantage.

## Reproducibility and privacy

Public experiment metadata is stored in `hardware_results/`. Detailed QPY
circuits, full decoded distributions, logs, and local preparation data remain
under `hardware_results/private/`, which is excluded from Git.

No API key, CRN, order identifier, or distribution-center identifier is
included in the public hardware result.
