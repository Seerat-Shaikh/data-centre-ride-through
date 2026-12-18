"""
Compute summary metrics and per-fault recovery from runs/*.npz.
Outputs are results_metrics.csv and recovery_by_fault.csv.

Usage: python analyze_results.py
"""
import os
from pathlib import Path
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
AUTONOMY_MIN = 5.0          # UPS autonomy used to judge battery use (typical value, paper Sec. III)


def load(path):
    with np.load(path, allow_pickle=False) as archive:
        d = dict(archive)
    for k in ("scen", "case", "site", "load_model"):
        d[k] = str(d[k])
    for k in ("share", "inertia", "ups_share", "P_dc", "transferred_MW", "Eblock_max", "Pblock_ups", "xf", "tstep"):
        d[k] = float(d[k])
    return d


def fault_mask(t, faults, after=0.05):
    m = np.zeros_like(t, bool)
    for ts, dd in faults:
        m |= (t >= ts) & (t <= ts + dd + after)
    return m


def recovery_rows(t, command, pre_fault, faults):
    """Report the first 99% command crossing strictly after clearance and before the next fault."""
    for i, (start, duration) in enumerate(faults):
        clear = start + duration
        next_start = faults[i + 1, 0] if i + 1 < len(faults) else np.inf
        valid = (t > clear) & (t < next_start)
        reached = t[valid & (command >= 0.99 * pre_fault)]
        elapsed = float(reached[0] - clear) if len(reached) else None
        peak = float(100 * command[valid].max() / pre_fault) if valid.any() else np.nan
        yield i + 1, elapsed, peak


def metrics(d, recoveries=None):
    t, v, f = d["t"], d["v"], d["f"]
    faults = d["faults"]
    t1 = faults[0, 0]
    f0 = float(np.mean(f[t < t1 - 0.01]))
    v0 = float(np.mean(v[t < t1 - 0.01]))
    ev = t >= t1
    post = ev & ~fault_mask(t, faults)
    dt = np.diff(t, prepend=t[0])

    # centre-of-inertia frequency
    df_up = float(np.max(f[ev]) - f0)
    df_dn = float(f0 - np.min(f[ev]))
    # early transient: largest rise within 1.5 s of the first fault (covers the first two faults of S1)
    df_early = float(np.max(f[ev & (t <= t1 + 1.5)]) - f0)
    # Use the median step to approximate a 0.5 s window. Event samples can shorten it.
    step = float(np.median(np.diff(t)))
    w = max(1, int(round(0.5 / step)))
    rocof = np.abs(f[w:] - f[:-w]) / (t[w:] - t[:-w])
    rocof_max = float(np.max(rocof[t[w:] > t1]))

    # cluster-bus voltage outside fault windows
    vmax = float(np.max(v[post]))
    vmin_post = float(np.min(v[post]))
    t_above_105 = float(np.sum(dt[post & (v > 1.05)]))
    v_end = float(np.mean(v[t > t[-1] - 1.0]))
    dip_min = [float(np.min(v[(t >= ts + 0.004) & (t <= ts + dd - 0.004)])) for ts, dd in faults]

    # cluster draw (logic record)
    tc, Pcmd = d["tc"], d["Pcmd"]
    P0 = d["P_dc"]
    dtc = np.diff(tc, prepend=tc[0])
    evc = tc >= t1
    shortfall_MWh = float(np.sum(np.clip(P0 - Pcmd[evc], 0, None) * dtc[evc]) / 3600)
    reduced_s = float(np.sum(dtc[evc & (Pcmd < 0.99 * P0)]))
    # Keep the original summary at its original precision. The maximum is
    # over completed recoveries only. The per-fault CSV includes interrupted ones.
    if recoveries is None:
        recoveries = list(recovery_rows(tc, Pcmd, P0, faults))
    completed = [seconds for _, seconds, _ in recoveries if seconds is not None]
    last = recoveries[-1][1]
    t_restore = last if last is not None else np.nan
    t_restore_max = max(completed, default=np.nan)

    E_total = float(d["Ebatt"][-1])
    E_block_cap = d["Pblock_ups"] * AUTONOMY_MIN / 60.0
    E_block_cap1 = d["Pblock_ups"] * 1.0 / 60.0
    # analytical upper bound, eq. (2): full UPS load on battery for each fault plus a 1 s restoration window
    P_ups = d["ups_share"] * P0
    E_bound = P_ups * float(np.sum(faults[:, 1]) + len(faults) * 1.0) / 3600
    return dict(
        scen=d["scen"], case=d["case"], share=d["share"], site=d["site"], inertia=d["inertia"],
        ups_share=d["ups_share"], load_model=d["load_model"], xf=d["xf"], tstep_ms=round(1000 * d["tstep"], 2),
        P_dc_MW=round(P0, 1),
        dip_min_pu=round(min(dip_min), 3), dip_max_pu=round(max(dip_min), 3),
        f0_Hz=round(f0, 4), df_up_mHz=round(1000 * df_up, 1), df_early_mHz=round(1000 * df_early, 1),
        df_down_mHz=round(1000 * df_dn, 1),
        df_end_mHz=round(1000 * (float(np.mean(f[t > t[-1] - 1.0])) - f0), 1),
        rocof_max_Hz_s=round(rocof_max, 3),
        V_pre_pu=round(v0, 3), V_max_post_pu=round(vmax, 3), V_min_post_pu=round(vmin_post, 3),
        t_above_105_s=round(t_above_105, 2), V_end_pu=round(v_end, 3),
        transferred_MW=round(d["transferred_MW"], 1),
        transferred_pct=round(100 * d["transferred_MW"] / P0, 1),
        shortfall_MWh=round(shortfall_MWh, 3), reduced_draw_s=round(reduced_s, 2),
        t_restore_after_last_s=round(t_restore, 2) if np.isfinite(t_restore) else np.nan,
        t_restore_max_s=round(t_restore_max, 2) if np.isfinite(t_restore_max) else np.nan,
        E_batt_MWh=round(E_total, 4), E_bound_MWh=round(E_bound, 4),
        E_vs_bound_pct=round(100 * E_total / E_bound, 1) if d["case"] != "C0" else np.nan,
        E_block_max_MWh=round(d["Eblock_max"], 4),
        E_block_pct_of_5min=round(100 * d["Eblock_max"] / E_block_cap, 2) if E_block_cap > 0 else np.nan,
        E_block_pct_of_1min=round(100 * d["Eblock_max"] / E_block_cap1, 2) if E_block_cap1 > 0 else np.nan,
    )


def main():
    from run_all import name_of, run_list

    folder = Path(HERE) / "runs"
    names = [name_of(kw) for kw in run_list()]
    missing = [name for name in names if not (folder / (name + ".npz")).is_file()]
    if missing:
        raise SystemExit(f"{len(missing)} study run(s) missing. Finish python run_all.py first.")
    rows, events = [], []
    for name in names:
        d = load(folder / (name + ".npz"))
        rec = list(recovery_rows(d["tc"], d["Pcmd"], d["P_dc"], d["faults"]))
        rows.append(metrics(d, rec))
        if d["case"] == "C0":
            continue  # C0 has no recovery controller.
        for i, elapsed, peak in rec:
            state = "reached"
            if elapsed is None:
                state = "not reached before next fault" if i < len(rec) else "not reached by end"
            events.append(dict(run=name, fault=i, status=state,
                               seconds_to_99pct=round(elapsed, 6) if elapsed is not None else np.nan,
                               peak_command_pct=round(peak, 4)))
    df = pd.DataFrame(rows).sort_values(["scen", "site", "share", "inertia", "ups_share", "load_model", "xf",
                                         "tstep_ms", "case"])
    # The original 37 runs share the 50% UPS, 5 ms C0 baseline across UPS
    # shares and time steps. UPS share affects the non-UPS reactive demand.
    # Restrict C0 selection explicitly so no extra run can duplicate a match.
    key = ["scen", "site", "share", "inertia", "load_model", "xf"]
    c0 = df[(df.case == "C0") & (df.tstep_ms == 5.0) & (df.ups_share == 0.5)].set_index(key, verify_integrity=True)[["df_up_mHz", "df_end_mHz", "V_max_post_pu"]]
    j = df.join(c0, on=key, rsuffix="_C0", validate="many_to_one")
    df["df_up_vs_C0_mHz"] = (j["df_up_mHz"] - j["df_up_mHz_C0"]).round(1)
    df["df_end_vs_C0_mHz"] = (j["df_end_mHz"] - j["df_end_mHz_C0"]).round(1)
    df["V_max_vs_C0_pu"] = (j["V_max_post_pu"] - j["V_max_post_pu_C0"]).round(3)
    df.to_csv(os.path.join(HERE, "results_metrics.csv"), index=False)
    pd.DataFrame(events).to_csv(Path(HERE) / "recovery_by_fault.csv", index=False)
    print(df.to_string(index=False))
    print("See recovery_by_fault.csv for all completed and incomplete returns in C1-C3.")

    # frequency response of the test system: lasting offset per MW moved to backup (C1 minus C0, S1, base load model)
    s1 = df[(df.scen == "S1") & (df.case == "C1") & (df.load_model == "z") & (df.tstep_ms == 5.0)
            & (df.transferred_MW > 0) & df.df_end_vs_C0_mHz.notna()]
    beta = s1.transferred_MW / (s1.df_end_vs_C0_mHz / 100.0)        # MW per 0.1 Hz
    print("\nfrequency response, MW per 0.1 Hz (C1 runs):", beta.round(0).tolist())


if __name__ == "__main__":
    main()
