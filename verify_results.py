"""Compare the two metrics tables and report per-fault C3 restoration for S1.

Run after run_all.py and analyze_results.py. This script never edits the study
inputs, time series or tables. All comparisons use the stored CSV precision.
"""
from pathlib import Path
import sys

import numpy as np
import pandas as pd

from analyze_results import recovery_rows

HERE = Path(__file__).resolve().parent
KEY = ["scen", "case", "share", "site", "inertia", "ups_share", "load_model",
       "xf", "tstep_ms"]
BASE = "S1_C3_sh0.10_weak_H1.0_u0.5.npz"


def read_table(path):
    table = pd.read_csv(path)
    if table.empty or table[KEY].isna().any().any():
        raise ValueError(f"{path.name} has no rows or has an incomplete run identifier.")
    return table.set_index(KEY, verify_integrity=True).sort_index().sort_index(axis=1)


def compare(folder):
    ref = read_table(folder / "reference" / "results_metrics.csv")
    result = read_table(folder / "results_metrics.csv")
    if len(ref) != 37:
        raise ValueError(f"Expected 37 reference rows, found {len(ref)}.")
    missing = ref.index.difference(result.index)
    extra = result.index.difference(ref.index)
    if len(missing) or len(extra):
        raise ValueError(f"Missing runs: {list(missing)}\nUnexpected runs: {list(extra)}")
    if not ref.columns.equals(result.columns):
        raise ValueError(f"Different columns: {list(ref.columns.symmetric_difference(result.columns))}")
    diffs = ref.compare(result, result_names=("reference", "regenerated"))
    if not diffs.empty:
        raise ValueError("Metrics differ at CSV precision. First differences:\n"
                         + diffs.head(10).to_string())
    print(f"Matched {len(ref)} configurations and all {len(ref.columns)} metrics per run.")


def report_recovery(path):
    print("S1, C3, bus 26, 10% cluster. Times start at fault clearance.")
    print("Fault    99% of cluster command     Peak command before next fault or end")
    with np.load(path, allow_pickle=False) as run:
        for i, elapsed, peak in recovery_rows(run["tc"], run["Pcmd"],
                                              run["P_dc"].item(), run["faults"]):
            when = "not reached" if elapsed is None else f"{elapsed:.4f} s"
            print(f"{i:>5}    {when:<27}{peak:>7.2f}%")
    print("Pcmd is the controller command. Pgrid is the recorded draw used in the figures.")


def check_events(folder):
    reference = pd.read_csv(folder / "reference" / "recovery_by_fault.csv")
    current = pd.read_csv(folder / "recovery_by_fault.csv")
    keys = ["run", "fault"]
    pd.testing.assert_frame_equal(
        reference.set_index(keys, verify_integrity=True).sort_index(),
        current.set_index(keys, verify_integrity=True).sort_index(),
        check_exact=True,
    )
    print(f"Matched {len(current)} fault records in the controlled cases.")


if __name__ == "__main__":
    try:
        compare(HERE)
        check_events(HERE)
        report_recovery(HERE / "runs" / BASE)
    except (OSError, ValueError, KeyError, AssertionError) as exc:
        sys.exit(f"Verification failed. {exc}\nRun run_all.py and analyze_results.py first.")
