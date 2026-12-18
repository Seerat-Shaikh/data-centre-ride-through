# Keeping Large Data Centres Connected Through Repeated Grid Faults

Simulation code for the study by Madison Sylvester, Seerat Nasrullah and Firouz Badrkhani Ajaei.

The model places 25 data-centre facilities on the IEEE 39-bus system and compares four ways of handling voltage dips. It tracks load transferred to backup, grid draw, frequency, voltage and energy delivered by the uninterruptible power supplies (UPS). The base cluster draws 585.64 MW at bus 26. The IEEE case is included with ANDES.

## Reproduce the study

Use Python 3.12 in a clean environment. ANDES 2.0.0 requires at least Python 3.11. The package versions in `requirements.txt` correspond to the Python 3.12 reproduction.

Open a terminal in the directory containing `run_all.py`. On Windows with Anaconda Prompt, create the environment once and activate it.

```bat
conda create -n dcgrid python=3.12 -y
conda activate dcgrid
```

On Linux or macOS with Python 3.12, use a virtual environment.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
```

Install dependencies and prepare ANDES once before starting the parallel workers.

```sh
python -m pip install -r requirements.txt
python -c "import andes; andes.prepare(quick=True, nomp=True)"
```

Run the following commands in order.

```sh
python run_all.py
python analyze_results.py
python make_figures.py
python verify_results.py
```

| Script | Purpose | Output |
| --- | --- | --- |
| `dc_ridethrough_sim.py` | Defines the grid, fault sequence and facility controls. Imported by the batch runner. | One simulation per call to `run()` |
| `run_all.py` | Runs 12 base cases, 17 sensitivity cases and 8 robustness checks. | 37 compressed time series under `runs/` |
| `analyze_results.py` | Computes the study metrics and prints the frequency response. | `results_metrics.csv` and `recovery_by_fault.csv` |
| `make_figures.py` | Draws the base S1 time series and the first 30 seconds of battery and grid response. | `fig_s1_timeseries.png` and `fig_return_detail.png` |
| `verify_results.py` | Checks both regenerated CSV files and prints per-fault restoration for base S1/C3. | Terminal output |

The [reference metrics](reference/results_metrics.csv) and two WebP previews in `reference/` are the supplied study outputs. Regenerated files go to the project root. The [fault-by-fault table](reference/recovery_by_fault.csv) was derived from the 37 study runs. The checker compares all run settings, values and blank fields at CSV precision. Plot dimensions and fonts can vary.

## Experiment design

| Scenario | Disturbance |
| --- | --- |
| S1 | Six faults with the timing and durations from the July 10, 2024 [NERC incident review](https://www.nerc.com/globalassets/our-work/reports/event-reports/incident_review_large_load_loss.pdf). The [actual fault](https://www.nerc.com/globalassets/our-work/white-papers/white-paper-large-load-disturbance-performance.pdf) was single-line-to-ground. The simulated faults are balanced three-phase approximations. |
| S2 | One fault cleared after five cycles. The line stays open. |
| S3 | Two five-cycle faults 20 seconds apart with an intervening successful reclose. |

| Case | Control | Return after a qualifying dip |
| --- | --- | --- |
| C0 | Reference load without UPS logic | No controller |
| C1 | Count voltage dips within 60 seconds | Four-second delay and ten-second ramp unless transferred to backup |
| C2 | Check voltage against low-voltage duration thresholds | Four-second delay and ten-second ramp |
| C3 | Same low-voltage thresholds as C2 | Half-second restoration ramp |

The base case assigns half of the load to the UPS. Sensitivities change the cluster size, connection bus, generator inertia or UPS fraction. Robustness checks vary the background loads, dip depth and time step. The reactances are 0.009 p.u. at bus 26 and 0.0055 p.u. at bus 16. The shallow-dip check uses 0.027 p.u.

## Read the results

- C1 uses calibrated transfer thresholds. Of 25 facilities, 2 transfer on the second qualifying dip, 21 on the third and 2 on the fourth. The split is an input to the model.
- The 80% UPS sensitivity uses the 50% UPS C0 reference. This is a shared baseline. The non-UPS load sets reactive demand, so C0 can change with the UPS fraction. The 2.5 ms sensitivity also uses the original 5 ms C0 reference.
- The figures show recorded grid draw (`Pgrid`). Restoration time uses the first sample at or above 99% of the pre-fault cluster command (`Pcmd`). In base S1/C3, the second dip interrupts the first return. It peaks at 98.98% before the second fault and reaches 99% about 0.50 s after each of the remaining five clearances. The summary field `t_restore_max_s` covers completed returns only. The event table includes every C1–C3 fault and marks incomplete returns. C0 has no recovery controller.
- The model keeps a transferred facility off-grid until the run ends. The paper's stepped return after a generator transfer is an analytical calculation outside these simulations.
- Post-fault voltage statistics exclude each fault and the next 50 ms. The voltage plot is zoomed to show recovery, so the deepest dips fall below the visible scale.

| Base S1 result | C1 | C2 | C3 |
| --- | ---: | ---: | ---: |
| Load transferred to backup (MW) | 585.6 | 0 | 0 |
| Battery energy (MWh) | 0.7582 | 3.1194 | 0.1486 |
| Time to 99% command after final clearance (s) | No return | 13.81 | 0.50 |

[View the grid response](reference/fig_s1_timeseries.webp) · [View the battery and return detail](reference/fig_return_detail.webp)

## Running again

The batch uses two worker processes by default. To change this, set `WORKERS` before launching the batch, for example `set WORKERS=1` in Anaconda Prompt. Runtime varies with the computer. The stock IEEE case can emit generator parameter warnings such as `xl <= xd2`.

The runner skips existing filenames. After changing model code or parameters, move the old `runs/` directory elsewhere before rerunning. If a run was interrupted while writing, move its incomplete file out of `runs/` and restart. Analyze only after all 37 files are present. The analyzer checks all filenames in the study run list before writing either CSV and ignores unrelated NPZ files. To reuse an existing run set, place its 37 archives in `runs/` and start with the analysis step.

Run `python -m unittest discover -s tests` for quick checks of the 99% threshold, event boundaries, missing recoveries and 50 ms voltage exclusion. These tests use small synthetic arrays.
