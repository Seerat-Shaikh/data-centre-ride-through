"""
make_figures.py: draws Figs. 2 and 3 of the paper from runs/*.npz (written by run_all.py).

Usage: python make_figures.py
Plain matplotlib; the sizes match an IEEE column (3.5 in wide, 9/8/7 pt text).
"""
import os
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = os.path.dirname(os.path.abspath(__file__))
COL = {"C0": "#6B6B6B", "C1": "#E69F00", "C2": "#4A9FD6", "C3": "#0B3C8C"}
LAB = {"C0": "C0 no logic", "C1": "C1 legacy", "C2": "C2 curve + legacy return", "C3": "C3 proposed"}
STY = {"C0": dict(lw=0.8, ls=(0, (2, 1.5))), "C1": dict(lw=1.0, ls="-"), "C2": dict(lw=1.0, ls=(0, (5, 2))),
       "C3": dict(lw=1.2, ls="-")}


def style():
    plt.rcParams.update({
        "font.family": "serif", "font.size": 9, "axes.labelsize": 9, "axes.titlesize": 9,
        "legend.fontsize": 8, "xtick.labelsize": 7, "ytick.labelsize": 7,
        "axes.spines.top": False, "axes.spines.right": False, "xtick.direction": "out",
        "ytick.direction": "out", "legend.frameon": False, "savefig.dpi": 400,
        "savefig.bbox": "tight", "pdf.fonttype": 42})


def load(scen, case, share=0.10, site="weak", H=1.0, u=0.5):
    p = os.path.join(HERE, "runs", f"{scen}_{case}_sh{share:.2f}_{site}_H{H:.1f}_u{u:.1f}.npz")
    return dict(np.load(p))


def letter(ax, k):
    ax.text(-0.25, 1.02, k, transform=ax.transAxes, fontweight="bold", fontsize=10, va="bottom", ha="left")


def fig_s1(path="fig_s1_timeseries.png"):
    """S1 replay, bus 26, 10 % share: voltage, COI frequency and cluster grid draw for C0, C1 and C3."""
    # Methods:
    # 1. Replay of the six fault times and durations NERC reports for July 10, 2024, on line 26-29 of the
    #    IEEE 39-bus system: three-phase fault at bus 26 through a reactance set so bus 26 falls to about 0.33 p.u.;
    #    the line trips after each fault and recloses onto it at the next.
    # 2. A 586 MW data centre cluster at bus 26 (10 % of system load) in 25 blocks, half of each block UPS-fed.
    # 3. RMS simulation in ANDES 2.0.0 with a fixed 5 ms step; the UPS logic of each case runs at every step.
    # 4. Frequency is the inertia-weighted centre-of-inertia frequency of the ten machines; draw is the
    #    real power the cluster's two loads draw at bus 26. Fault windows are not masked.
    # 5. The voltage axis is zoomed to 0.97-1.10 p.u. on purpose, so the dips of each fault run off scale.
    runs = {c: load("S1", c) for c in ("C0", "C1", "C3")}
    fig, axs = plt.subplots(3, 1, figsize=(3.5, 4.1), sharex=True)
    t0 = runs["C0"]["faults"][0, 0]
    for c in ("C1", "C3", "C0"):
        r = runs[c]
        axs[0].plot(r["t"] - t0, r["v"], color=COL[c], label=LAB[c], **STY[c])
        axs[1].plot(r["t"] - t0, r["f"], color=COL[c], **STY[c])
        axs[2].plot(r["tc"] - t0, r["Pgrid"], color=COL[c], **STY[c])
    for ts, d in runs["C0"]["faults"]:                    # fault times, in every panel
        for ax in axs:
            ax.axvline(ts - t0, color="#B0B0B0", lw=0.6, ls=(0, (1, 2)), zorder=0)
    axs[0].axhline(1.05, color="#6B6B6B", lw=0.6, ls="--", zorder=0)
    axs[0].text(48, 1.054, "1.05 p.u.", fontsize=7, color="#6B6B6B", va="bottom", ha="center")
    axs[0].set_ylabel("Voltage (p.u.)")
    axs[1].set_ylabel("Frequency (Hz)")
    axs[2].set_ylabel("Draw (MW)")
    axs[2].set_xlabel("Time from first fault (s)")
    axs[0].set_ylim(0.97, 1.10)   # zoomed on purpose: the dips fall below the axis
    axs[1].ticklabel_format(axis="y", useOffset=False)
    for ax, k in zip(axs, "abc"):
        ax.margins(x=0.01)
        letter(ax, k)
    h, l = axs[0].get_legend_handles_labels()
    order = [l.index(LAB[c]) for c in ("C0", "C1", "C3")]
    fig.legend([h[i] for i in order], [l[i] for i in order], loc="upper center", ncol=3,
               bbox_to_anchor=(0.55, 1.03), handlelength=1.8, columnspacing=1.0)
    fig.align_ylabels(axs)
    fig.tight_layout(h_pad=0.4, rect=(0, 0, 1, 0.955))
    fig.savefig(os.path.join(HERE, path))
    return fig


def fig_return(path="fig_return_detail.png"):
    """First 30 s of S1: cluster grid draw and battery energy for C1, C2 and C3."""
    # Methods:
    # 1. Same S1 runs as Fig. 2 (bus 26, 10 % share, 50 % UPS-fed), from 1 s before the first fault to 30 s after.
    # 2. Draw is the cluster's real power at bus 26. Battery energy is the energy the UPS batteries supply,
    #    summed over the 25 blocks and integrated at every 5 ms step; blocks moved to backup are no longer counted.
    # 3. C1 counts dips and transfers blocks to backup; C2 rides through on the voltage-time curve but
    #    returns after a 4 s delay and a 10 s ramp; C3 rides through and returns within 0.5 s.
    runs = {c: load("S1", c) for c in ("C1", "C2", "C3")}
    fig, axs = plt.subplots(2, 1, figsize=(3.5, 2.6), sharex=True)
    t0 = runs["C1"]["faults"][0, 0]
    for c in ("C1", "C2", "C3"):
        r = runs[c]
        m = (r["tc"] - t0 >= -1) & (r["tc"] - t0 <= 30)
        axs[0].plot(r["tc"][m] - t0, r["Pgrid"][m], color=COL[c], label=LAB[c], **STY[c])
        axs[1].plot(r["tc"][m] - t0, r["Ebatt"][m], color=COL[c], **STY[c])
    axs[0].set_ylabel("Draw (MW)")
    axs[1].set_ylabel("Battery (MWh)")
    axs[1].set_xlabel("Time from first fault (s)")
    for ax, k in zip(axs, "ab"):
        ax.margins(x=0.01)
        letter(ax, k)
    h, l = axs[0].get_legend_handles_labels()
    fig.legend(h, l, loc="upper center", ncol=2, bbox_to_anchor=(0.55, 1.05), handlelength=1.8, columnspacing=1.0)
    fig.align_ylabels(axs)
    fig.tight_layout(h_pad=0.4, rect=(0, 0, 1, 0.92))
    fig.savefig(os.path.join(HERE, path))
    return fig


if __name__ == "__main__":
    style()
    fig_s1(); fig_return()
    print("figures written")
