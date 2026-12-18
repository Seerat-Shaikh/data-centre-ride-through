
"""
dc_ridethrough_sim.py

Defines the simulation model for "Keeping Large Data Centres Connected Through Repeated Grid Faults"
(Sylvester, Nasrullah, Badrkhani Ajaei, IEEE I&CPS 2027 draft) using only Python.

Grid: IEEE 39-bus system as shipped with ANDES (GENROU machines, IEEEX1 exciters, TGOV1N governors,
IEEEST stabilizers), RMS time-domain simulation with a default 5 ms step. Data centre cluster: two ANDES
PQ loads at one bus (UPS-fed IT load and the rest of the site). At every integration step, ANDES's
perturbation hook (TDS.callpert) calls Python logic for 25 equal-sized blocks that reproduces either legacy
dip counting or the proposed curve-based ride-through, and re-sets the two loads at that step.

Use Python 3.12 with ANDES 2.0.0. Install dependencies with python -m pip install -r requirements.txt.
"""
import warnings, numpy as np, pandas as pd, andes
warnings.filterwarnings('ignore', category=FutureWarning)

F0 = 60.0
CASE = andes.get_case("ieee39/ieee39_full.xlsx")

# NERC incident review, July 10 2024: fault start times (s, relative to the first fault) and durations (s)
S1_FAULTS = [(0.000, 0.042), (0.532, 0.066), (15.860, 0.058), (21.279, 0.050), (76.249, 0.066), (81.665, 0.059)]

SITES = {  # cluster bus, faulted line, fault location (close-in: cluster-bus end of the line)
    "weak":   dict(bus=26, line="Line_33", fault_bus=26),   # |Zth| 0.0161 p.u. (~6.2 GVA); N-1 secure
    "strong": dict(bus=16, line="Line_21", fault_bus=16),   # |Zth| 0.0093 p.u. (~10.7 GVA)
}

# IESO draft voltage ride-through curve (p.u., max duration s) for the proposed logic
VRT_CURVE = [(0.2, 0.16), (0.5, 0.25), (0.8, 0.5), (0.9, 2.0)]

def scenario(name, t0=2.0):
    """Return (faults [(t_start, dur)], line toggle times, simulation end)."""
    if name == "S1":       # replay of the July 2024 reclosing sequence onto a permanent fault
        faults = [(t0 + a, d) for a, d in S1_FAULTS]
        tog = []
        for k, (ts, d) in enumerate(faults):
            if k > 0: tog.append(ts)          # reclose (line back in, onto the fault)
            tog.append(ts + d)                # trip (line out)
        return faults, tog, t0 + 98.0
    if name == "S2":       # one three-phase fault cleared in 5 cycles; line stays out
        return [(t0, 5 / 60)], [t0 + 5 / 60], t0 + 28.0
    if name == "S3":       # two disturbances 20 s apart (IESO repeated-disturbance case)
        tog = [t0 + 5 / 60, t0 + 1.0, t0 + 20 + 5 / 60]   # trip, successful reclose, trip
        return [(t0, 5 / 60), (t0 + 20.0, 5 / 60)], tog, t0 + 38.0
    raise ValueError(name)


class Cluster:
    """Aggregate of n equal-sized blocks; each block applies the UPS logic of the chosen case."""
    def __init__(self, P_mw, ups_share, case, n=25, seed=1,
                 legacy_delay=4.0, legacy_ramp=10.0, restore_ramp=0.5):
        self.case, self.n = case, n
        self.Pb = P_mw / n                       # MW per block
        self.s = ups_share
        rng = np.random.default_rng(seed)
        self.vdrop = np.linspace(0.5, 0.7, n)    # legacy dropout thresholds, spread across blocks
        k2, k4 = round(0.08 * n), round(0.08 * n)            # 84 % of blocks transfer at the 3rd dip
        self.count_thr = np.array([2] * k2 + [3] * (n - k2 - k4) + [4] * k4)
        rng.shuffle(self.count_thr)
        self.legacy_delay, self.legacy_ramp, self.restore_ramp = legacy_delay, legacy_ramp, restore_ramp
        self.transferred = np.zeros(n, bool); self.t_transfer = np.full(n, np.nan)
        self.dips = [[] for _ in range(n)]
        self.in_dip = np.zeros(n, bool); self.dip_start = np.zeros(n); self.counted = np.zeros(n, bool)
        self.recover_t = np.full(n, -1e9)        # time voltage last recovered
        self.frac = np.ones(n)                   # UPS grid draw as a fraction of block IT load
        self.below_t = {v: np.full(n, np.nan) for v, _ in VRT_CURVE}
        self.E_batt = np.zeros(n)                # MWh supplied by each block's battery

    def step(self, t, V, dt):
        """Update block states for bus voltage V over the last dt; return UPS and rest grid draw (MW)."""
        n = self.n
        # battery energy over the last interval at the previous draw fraction
        on = ~self.transferred
        self.E_batt[on] += (1 - self.frac[on]) * self.s * self.Pb * dt / 3600
        if self.case == "C0":
            return 0.0, 0.0
        legacy_dip = self.case == "C1"
        thr = self.vdrop if legacy_dip else np.full(n, 0.8)
        dip = V < thr
        for j in range(n):
            if self.transferred[j]:
                continue
            if dip[j] and not self.in_dip[j]:
                self.in_dip[j], self.dip_start[j], self.counted[j] = True, t, False
            if dip[j] and legacy_dip and not self.counted[j] and t - self.dip_start[j] >= 0.020:
                self.counted[j] = True
                self.dips[j] = [x for x in self.dips[j] if t - x <= 60.0] + [t]
                if len(self.dips[j]) >= self.count_thr[j]:
                    self.transferred[j], self.t_transfer[j] = True, t
                    continue
            if not dip[j] and self.in_dip[j]:
                self.in_dip[j], self.recover_t[j] = False, t
        # proposed / C2: voltage-time curve check (real outage => transfer)
        if self.case in ("C2", "C3"):
            for v, tmax in VRT_CURVE:
                b = self.below_t[v]
                below = (V < v) & ~self.transferred
                b[below & np.isnan(b)] = t
                b[~below] = np.nan
                out = below & (t - b > tmax)
                self.transferred[out] = True; self.t_transfer[out] = t
        # UPS grid draw fraction
        for j in range(n):
            if self.transferred[j]:
                self.frac[j] = 0.0; continue
            if self.in_dip[j]:
                if self.case == "C1":
                    self.frac[j] = 0.0                       # momentary cessation onto battery
                else:
                    self.frac[j] = 0.0 if V < 0.5 else V     # proportional reduction (constant current)
                continue
            since = t - self.recover_t[j]
            if self.case in ("C1", "C2"):                    # legacy return: delay, then linear ramp
                r = 1.0 if since > self.legacy_delay + self.legacy_ramp else max(0.0, (since - self.legacy_delay) / self.legacy_ramp)
                self.frac[j] = r if since < self.legacy_delay + self.legacy_ramp + 1 else 1.0
            else:                                            # proposed: back to full draw within 0.5 s
                self.frac[j] = min(1.0, max(self.frac[j], since / self.restore_ramp)) if since < self.restore_ramp else 1.0
        live = ~self.transferred
        P_ups = float(np.sum(self.frac * live) * self.s * self.Pb)
        P_rest = float(np.sum(live) * (1 - self.s) * self.Pb)
        return P_ups, P_rest


def run(scen="S1", case="C1", share=0.10, site="weak", inertia=1.0, ups_share=0.5, xf=None, tstep=0.005,
        t_end=None, load_model="z"):
    """Simulate one scenario/case. The UPS logic runs at every integration step through ANDES's
    perturbation hook (TDS.callpert), so the whole event is one continuous simulation.
    load_model: "z" = background loads at constant impedance in the time-domain run (ANDES default);
                "i" = background loads at constant current. In C1-C3 the facility
                uses the same control law in both. C0 follows the background model."""
    faults, toggles, t_end0 = scenario(scen)
    t_end = t_end0 if t_end is None else t_end
    st = SITES[site]
    ss = andes.load(CASE, setup=False, no_output=True, default_config=True)
    if load_model == "i":
        ss.PQ.config.p2i, ss.PQ.config.p2z, ss.PQ.config.q2i, ss.PQ.config.q2z = 1, 0, 1, 0
    elif load_model != "z":
        raise ValueError(load_model)
    total_p = float(np.sum(ss.PQ.p0.v))                      # p.u. on 100 MVA
    P_dc = share * total_p * 100                              # MW
    s_ups, s_rest = ups_share * P_dc / 100, (1 - ups_share) * P_dc / 100
    ss.add("PQ", dict(idx="DC_UPS", name="DC_UPS", bus=st["bus"], p0=s_ups, q0=0.0))
    ss.add("PQ", dict(idx="DC_REST", name="DC_REST", bus=st["bus"], p0=s_rest, q0=0.33 * s_rest))
    xf = XF_DEFAULT[site] if xf is None else xf
    for ts, d in faults:
        ss.add("Fault", dict(bus=st["fault_bus"], tf=ts, tc=ts + d, xf=xf, rf=0.0))
    for tt in toggles:
        ss.add("Toggle", dict(model="Line", dev=st["line"], t=tt))
    ss.setup()
    ss.Toggle.set("t", "Toggler_1", 1e6, base="device")      # disable the case's built-in generator trip
    k = 1.0 - share                                           # scale other loads so dispatch is unchanged
    for i, idx in enumerate(ss.PQ.idx.v):
        if idx in ("DC_UPS", "DC_REST"): continue
        ss.PQ.set("p0", idx, ss.PQ.p0.vin[i] * k, base="device"); ss.PQ.set("q0", idx, ss.PQ.q0.vin[i] * k, base="device")
    for i, idx in enumerate(ss.GENROU.idx.v):
        ss.GENROU.set("M", idx, ss.GENROU.M.vin[i] * inertia, base="device")
    if not ss.PFlow.run():
        raise RuntimeError("power flow did not converge")
    ss.TDS.config.no_tqdm = 1
    ss.TDS.config.fixt = 1; ss.TDS.config.tstep = tstep
    ss.TDS.config.tf = t_end
    ss.TDS.init()
    uU, uR = ss.PQ.idx2uid("DC_UPS"), ss.PQ.idx2uid("DC_REST")
    vb = ss.Bus.v.a[ss.Bus.idx2uid(st["bus"])]
    V0 = float(ss.dae.y[vb])                                  # pre-fault cluster-bus voltage
    G0, B0 = s_rest / V0**2, 0.33 * s_rest / V0**2            # rest of site as an admittance (p.u.)
    om_a = ss.GENROU.omega.a; w = np.array(ss.GENROU.M.v, float)   # system-base 2H weights
    cl = Cluster(P_dc, ups_share, case)
    rec = []
    state = {"t": 0.0}
    zmode = load_model == "z"

    def pert(t, system):
        t = float(t)
        dt = max(0.0, t - state["t"]); state["t"] = t
        V = float(system.dae.y[vb])
        if case != "C0":
            P_ups, P_rest = cl.step(t, V, dt)
            Vc = max(V, 0.05)
            fr = P_rest / (s_rest * 100) if s_rest > 0 else 0.0     # share of the rest of site still on the grid
            if zmode:      # loads read as P = Req V^2
                system.PQ.Req.v[uU] = P_ups / 100 / Vc**2            # constant-power UPS draw at this voltage
                system.PQ.Req.v[uR] = G0 * fr; system.PQ.Xeq.v[uR] = B0 * fr
            else:          # loads read as P = Ipeq V
                system.PQ.Ipeq.v[uU] = P_ups / 100 / Vc
                system.PQ.Ipeq.v[uR] = G0 * fr * V; system.PQ.Iqeq.v[uR] = B0 * fr * V
        if dt > 0 or not rec:
            f = F0 * float(np.sum(w * system.dae.x[om_a]) / np.sum(w))
            # grid draw at the perturbation hook (MW), evaluated at the voltage available to the controller
            if zmode:
                p_grid = 100 * (system.PQ.Req.v[uU] + system.PQ.Req.v[uR]) * V**2
            else:
                p_grid = 100 * (system.PQ.Ipeq.v[uU] + system.PQ.Ipeq.v[uR]) * V
            P_cmd = P_dc if case == "C0" else P_ups + P_rest
            rec.append((t, V, f, float(p_grid), P_cmd, float(np.sum(cl.transferred) * cl.Pb), float(np.sum(cl.E_batt))))

    ss.TDS.callpert = pert
    ss.TDS.run()
    if ss.TDS.busted and ss.dae.t < t_end - 2 * tstep:
        raise RuntimeError(f"TDS stopped at t={float(ss.dae.t):.4f} s: {ss.TDS.err_msg}")
    ts = ss.dae.ts
    tt = np.asarray(ts.t)
    vfull = np.asarray(ts.y[:, vb]); ffull = F0 * (np.asarray(ts.x[:, om_a]) @ w) / np.sum(w)
    r = np.array(rec)
    return dict(scen=scen, case=case, share=share, site=site, inertia=inertia, ups_share=ups_share,
                load_model=load_model, xf=xf, tstep=tstep,
                P_dc=P_dc, faults=faults, t=tt, v=vfull, f=ffull,
                tc=r[:, 0], vc=r[:, 1], fc=r[:, 2], Pgrid=r[:, 3], Pcmd=r[:, 4], Ptr=r[:, 5], Ebatt=r[:, 6],
                Eblock_max=float(np.max(cl.E_batt)) if case != "C0" else 0.0, Pblock_ups=cl.s * cl.Pb,
                transferred_MW=float(np.sum(cl.transferred) * cl.Pb), t_transfer=cl.t_transfer.copy())


XF_DEFAULT = {"weak": 0.009, "strong": 0.0055}   # tuned so the cluster bus dips to about 0.3 p.u. (NERC: 0.25-0.40)
