
"""
run_all.py: runs every simulation behind the paper's results and saves each to runs/<name>.npz.
Usage: python run_all.py            (uses 2 worker processes; set WORKERS to change)
"""
import os, sys, time, itertools, numpy as np
from concurrent.futures import ProcessPoolExecutor, as_completed
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dc_ridethrough_sim as sim

BASE = dict(share=0.10, site="weak", inertia=1.0, ups_share=0.5)
XF_SHALLOW = 0.027        # fault reactance (p.u.) that gives a shallower dip at bus 26, about 0.6 p.u.


def run_list():
    runs = []
    for scen, case in itertools.product(["S1", "S2", "S3"], ["C0", "C1", "C2", "C3"]):
        runs.append(dict(BASE, scen=scen, case=case))
    sens = [dict(share=0.05), dict(share=0.20), dict(site="strong"), dict(inertia=0.5), dict(inertia=2.0), dict(ups_share=0.8)]
    for s in sens:
        for case in ["C0", "C1", "C3"]:
            if "ups_share" in s and case == "C0":
                continue  # The 80% UPS comparison uses the 50% UPS C0 reference by design.
            runs.append(dict(BASE, scen="S1", case=case, **s))
    # robustness checks: other loads as constant current, a shallower dip, and a halved time step
    for case in ["C0", "C1", "C3"]:
        runs.append(dict(BASE, scen="S1", case=case, load_model="i"))
        runs.append(dict(BASE, scen="S1", case=case, xf=XF_SHALLOW))
    # The smaller-step comparison uses the base 5 ms C0 reference.
    for case in ["C1", "C3"]:
        runs.append(dict(BASE, scen="S1", case=case, tstep=0.0025))
    return runs


def name_of(kw):
    n = f"{kw['scen']}_{kw['case']}_sh{kw['share']:.2f}_{kw['site']}_H{kw['inertia']:.1f}_u{kw['ups_share']:.1f}"
    if kw.get("load_model", "z") != "z":
        n += f"_L{kw['load_model']}"
    if kw.get("xf") is not None:
        n += f"_xf{kw['xf']:.3f}"
    if kw.get("tstep", 0.005) != 0.005:
        n += f"_dt{kw['tstep'] * 1000:g}ms"
    return n


def one(kw):
    t0 = time.time()
    r = sim.run(**kw)
    out = {k: np.asarray(v) for k, v in r.items() if k != "faults"}
    out["faults"] = np.asarray(r["faults"], float)
    # An interrupted write must not look like a completed simulation on restart.
    path = os.path.join("runs", name_of(kw) + ".npz")
    with open(path + ".part", "wb") as stream:
        np.savez_compressed(stream, **out)
    os.replace(path + ".part", path)
    return name_of(kw), round(time.time() - t0, 1)


if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    os.makedirs("runs", exist_ok=True)
    todo = [kw for kw in run_list() if not os.path.exists(os.path.join("runs", name_of(kw) + ".npz"))]
    print(f"{len(todo)} runs to do", flush=True)
    with ProcessPoolExecutor(max_workers=int(os.environ.get("WORKERS", "2"))) as ex:
        futs = [ex.submit(one, kw) for kw in todo]
        for f in as_completed(futs):
            print(*f.result(), flush=True)
