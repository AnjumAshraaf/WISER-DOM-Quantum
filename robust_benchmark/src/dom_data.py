"""
DOM data-loading helpers for the WISER x Nestle challenge.

Central place for file paths + typed loaders so notebooks stay clean.
All paths are resolved relative to the repo root (parent of this file's dir).
"""
from __future__ import annotations
from pathlib import Path
import pandas as pd

REPO = Path(__file__).resolve().parents[1]
DATA = REPO / "DOM-data"
INPUT = DATA / "input data"

FILES = {
    "orders":       INPUT / "input_order data.csv",
    "capacity":     INPUT / "input_capacity_planning.csv",   # DC x SKU x date inventory
    "throughput":   INPUT / "input_throughput_capacity.csv", # DC x date case/pallet pick capacity
    "dock":         INPUT / "input_dock_capacity.csv",       # DC x date dock appointments
    "shipping":     INPUT / "input_shipping_cost_data.csv",  # zip3 -> zip cost/distance per plant
    "ref_order":    DATA / "Output_order_level_data.csv",    # Nestle reference solution (order level)
    "ref_sku":      DATA / "output_order_sku_level_data.csv",# reference solution (order x SKU level)
}


def load(name: str, **kwargs) -> pd.DataFrame:
    """Load one named table as a DataFrame."""
    if name not in FILES:
        raise KeyError(f"unknown table {name!r}; choices: {list(FILES)}")
    return pd.read_csv(FILES[name], low_memory=False, **kwargs)


def load_all() -> dict[str, pd.DataFrame]:
    """Load every table into a dict keyed by short name."""
    return {name: load(name) for name in FILES}


def shapes() -> pd.DataFrame:
    """Quick (rows, cols) summary of every table."""
    rows = []
    for name in FILES:
        df = load(name)
        rows.append({"table": name, "rows": len(df), "cols": df.shape[1],
                     "file": FILES[name].name})
    return pd.DataFrame(rows)


if __name__ == "__main__":
    print(shapes().to_string(index=False))
