# Model Scope and Validation Notes

## Purpose

This document clarifies the scope of the implemented Distributed Order
Management models and records the validation checks required before submission.

## Implemented optimization scope

The repository implements a transparent horizon-level surrogate of the Nestle
Distributed Order Management problem.

The implemented objective is:

    net value = captured revenue - shipping cost

Unfilled demand is therefore treated as an implicit lost-sale effect. Explicit
customer penalty or fine variables are not currently included in the optimized
objective.

The implemented model uses:

- one distribution center per order;
- a single inventory pool for each DC and SKU over the planning horizon;
- a minimum five-percentage-point fill-rate improvement for a divert;
- a minimum 100 additional cases for a divert;
- aggregate horizon-level dock availability;
- binary divert decisions.

The model does not currently enforce:

- date-phased inventory and replenishment;
- explicit customer penalty variables;
- daily throughput constraints;
- detailed case-pick and pallet-pick constraints;
- transportation lead-time and holiday rules.

Therefore, CBC proves optimality for the documented horizon-level surrogate,
not for every operational rule in the full Nestle proof-of-concept formulation.

## Quantum experiment scope

The quantum notebook does not encode the complete 359-focus-order problem.

It constructs a deliberately reduced surrogate containing:

- six selected divert options;
- one reduced capacity constraint;
- three slack variables;
- nine total QUBO variables or qubits.

The reduced QUBO is solved using an exact eigensolver, QAOA with Qiskit
StatevectorSampler, and simulated annealing. Its result is cross-checked against
an OR-Tools model of the same reduced subset.

This validates the reduced encoding, but it does not establish quantum advantage
or prove equivalence with the complete operational model.

## Authoritative headline result

The full-precision MILP gain is approximately:

    242149.996780

It must be rounded once to:

    $242,150

The value $242,151 can appear when already-rounded order-level gains are summed.
That is a display-rounding artifact and should not be used as the authoritative
headline.

## Required validation checks

Before final submission:

1. Replay all published MILP decisions against a single live inventory pool.
2. Verify that each selected divert satisfies the fill-rate and extra-case rules.
3. Confirm that scorecard values match the generated decision files.
4. Distinguish exploratory Notebook 02 from canonical Notebook 02b.
5. Report QAOA backend, seeds, repetitions, best result and median result.
6. Label qubit-scaling results as illustrative projections.
7. Label the exact-cover versus LP experiment as an artificial stress test.
8. Anonymize order, customer and DC identifiers in public artifacts.

## Contribution

Prepared as an independent validation, reproducibility and scientific-scope
review of the WISER DOM optimization pipeline.
