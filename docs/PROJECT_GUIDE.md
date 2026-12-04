# Project Guide — Carbon-Aware Scheduling for Data Centres

**IS6611 Applied Research in Business Analytics · Group 11**

A complete walkthrough of the project: what it does, how it is built, how to run
it, how to read the outputs, and how to extend it.

---

## Table of Contents

1. [What This Project Does](#1-what-this-project-does)
2. [Core Concepts (for newcomers)](#2-core-concepts)
3. [Prerequisites & Setup](#3-prerequisites--setup)
4. [Project Structure](#4-project-structure)
5. [The Data Flow](#5-the-data-flow)
6. [How to Run Everything](#6-how-to-run-everything)
7. [Phase-by-Phase Walkthrough](#7-phase-by-phase-walkthrough)
8. [Configuration Reference](#8-configuration-reference)
9. [Outputs Reference](#9-outputs-reference)
10. [Key Numbers](#10-key-numbers)
11. [Troubleshooting](#11-troubleshooting)
12. [What Remains](#12-what-remains)

---

## 1. What This Project Does

Data centres and HPC facilities run around the clock, but the carbon footprint of
the electricity they draw changes every hour as the grid's generation mix shifts
between clean sources (nuclear, hydro, wind, solar) and fossil fuels (coal, gas).
Most schedulers ignore this and run jobs whenever a node is free — often during the
dirtiest hours.

This project **forecasts grid carbon intensity 48 hours ahead** and identifies the
cleanest windows so that **delay-tolerant workloads** can be shifted into them,
cutting Scope 2 carbon emissions **at zero hardware cost** with **no reduction in
computation**.

It is validated on real data from the **ORNL Summit supercomputer** and the
**Tennessee Valley Authority (TVA)** electricity grid, but the method replicates to
any in-premise data centre running flexible workloads (batch ETL, backups, ML
training, report generation).

---

## 2. Core Concepts

**Carbon intensity (CI)** — how much CO₂ is emitted per unit of electricity, in
**gCO₂/kWh**. Higher = dirtier. It changes hourly with the grid's fuel mix.

**Delay-tolerant workload** — a job that does not need to run immediately (e.g. a
batch simulation due "this week"). These can be shifted to cleaner hours. The
opposite is a **time-critical** job (real-time, hard deadline).

**Scope 2 emissions** — indirect emissions from purchased electricity. For data
centres this is the dominant footprint and is mandated for disclosure under the EU
**CSRD** (Corporate Sustainability Reporting Directive) from 2025.

**The opportunity** — if a flexible job runs when the grid is 70% nuclear instead of
60% coal, it emits far less CO₂ for the same computation.

---

## 3. Prerequisites & Setup

### Requirements
- Python 3.11+ (developed on 3.13)
- ~5 GB free disk (raw Parquet data)
- A free EIA API key — register at https://www.eia.gov/opendata/

### Install

```bash
cd "HPC Optimizer"
pip install -r requirements.txt
```

**macOS + XGBoost note:** XGBoost needs the OpenMP runtime. If you have Homebrew:
`brew install libomp`. If not, point XGBoost at scikit-learn's bundled copy (no
admin rights needed):

```bash
SKL=$(python3 -c "import sklearn,os;print(os.path.join(os.path.dirname(sklearn.__file__),'.dylibs'))")
XGB=$(python3 -c "import xgboost,os;print(os.path.join(os.path.dirname(xgboost.__file__),'lib','libxgboost.dylib'))")
install_name_tool -add_rpath "$SKL" "$XGB"
```

### Configure secrets

```bash
cp .env.example .env
# edit .env → EIA_API_KEY=your_key_here
```

### Add raw data
Place the 5 ORNL Parquet files in `data/raw/`:
```
data/raw/20200120.parquet   data/raw/20200820.parquet
data/raw/20210220.parquet   data/raw/20210810.parquet
data/raw/20220120.parquet
```
The TVA supply CSV is fetched automatically by Notebook 01 (or the pipeline) if not
already present.

---

## 4. Project Structure

```
HPC Optimizer/
├── config/
│   └── settings.py              # SINGLE source of truth — all constants & paths
├── data/
│   ├── raw/                     # 5 Parquet + supply CSV   (gitignored, large)
│   └── processed/               # pipeline outputs + charts (gitignored)
├── src/
│   ├── acquisition/
│   │   └── eia_fetcher.py       # EIA API client (paginated, idempotent)
│   ├── data/
│   │   ├── demand_processor.py  # ORNL Parquet → hourly cluster metrics
│   │   ├── supply_processor.py  # TVA CSV → hourly carbon intensity
│   │   └── integrator.py        # join demand × supply → carbon metrics
│   ├── models/
│   │   ├── features.py          # 27 engineered forecasting features
│   │   ├── evaluation.py        # split, metrics, rolling-origin harness
│   │   ├── forecaster.py        # Baseline, SARIMA, Prophet, XGBoost, LSTM, sklearn models
│   │   ├── optimizer.py         # Greedy, LP (PuLP/CBC), carbon-blind, load-shift LP, carbon+cost
│   │   ├── pricing.py           # Representative Time-of-Use tariff
│   │   └── simulator.py         # Event-driven scheduler with preemption
│   └── utils/
│       └── logger.py            # shared logging format
├── pipelines/
│   └── run_integration.py       # one-command end-to-end runner
├── notebooks/
│   ├── 01_data_acquisition.ipynb
│   ├── 02_data_integration.ipynb
│   ├── 03_descriptive_eda.ipynb
│   ├── 04_forecasting.ipynb
│   └── 05_optimisation.ipynb
├── scripts/                     # dashboard data build, report PDFs, CAISO & per-fuel experiments
├── app/
│   ├── main.py                  # Streamlit dashboard (Ops Manager + CSRD views)
│   └── data/                    # small precomputed CSV/JSON the dashboard reads
├── diagrams/                    # as-is, to-be, technology architecture (draw.io)
├── docs/
│   ├── PROJECT_GUIDE.md         # this file
│   ├── DEPLOY.md                # Streamlit Community Cloud deployment
│   └── report/                  # full report + companion PDFs
├── requirements.txt
├── .env.example
└── README.md
```

**Design principle:** nothing is hardcoded in processing code. Every path,
threshold, and factor lives in `config/settings.py`. Modules are imported by both
the pipeline runner and the notebooks, so there is one implementation, used
everywhere.

---

## 5. The Data Flow

```
  ORNL Parquet (5 days)          EIA API (TVA grid)
   6.8M rows/day                  280,503 rows
        │                              │
        ▼                              ▼
  demand_processor.py            supply_processor.py
   UTC→Eastern                    long→wide pivot
   GPU>250W = active              carbon intensity calc
   minute→hourly rollup           rolling + calendar features
        │                              │
        ▼                              ▼
  demand_engineered.csv          supply_engineered.csv
   (120 rows)                     (35,060 rows)
        │                              │
        └──────────────┬───────────────┘
                       ▼
                 integrator.py
            join on Eastern hour
            baseline vs optimised CO₂
                       │
                       ▼
              integrated.csv (120 rows)
                       │
          ┌────────────┴────────────┐
          ▼                         ▼
   03_descriptive_eda         features.py → forecaster.py
   (patterns & insights)      (48h CI forecast, XGBoost)
```

**Why 120 demand rows?** 5 snapshot days × 24 hours = 120. Each row is one hour of
the entire 4,626-node cluster on one observed day.

---

## 6. How to Run Everything

### Option A — One command (recommended)

```bash
python pipelines/run_integration.py          # full pipeline (Steps 1–3)
python pipelines/run_integration.py --force   # re-run from scratch
python pipelines/run_integration.py --demand-only   # ORNL only
python pipelines/run_integration.py --supply-only   # TVA only
```

This produces `demand_engineered.csv`, `supply_engineered.csv`, and
`integrated.csv` in `data/processed/`.

### Option B — Notebooks (for exploration & charts)

Run in order:

| Notebook | Produces |
|----------|----------|
| `01_data_acquisition.ipynb` | Source inspection, GPU threshold validation, data-quality summary |
| `02_data_integration.ipynb` | Runs pipeline, demand/supply/carbon charts |
| `03_descriptive_eda.ipynb` | 11 EDA charts incl. the "moving clean window" insight |
| `04_forecasting.ipynb` | Model comparison, 5 forecasting charts |
| `05_optimisation.ipynb` | Greedy vs LP scheduling, load-shift LP, savings hierarchy |

To execute a notebook headless (and save outputs in place):
```bash
python -m jupyter nbconvert --to notebook --execute --inplace notebooks/03_descriptive_eda.ipynb
```

### Build the forecasting feature table directly
```bash
python -c "import sys; sys.path.insert(0,'.'); from src.models.features import build_features; build_features()"
```

---

## 7. Phase-by-Phase Walkthrough

### Phase 1 — Data Acquisition & Integration

**Acquisition.** Two sources: ORNL Summit telemetry (hardware sensors — BMC for PSU
input power, NVIDIA DCGM for GPU power) downloaded as Parquet, and TVA grid
generation fetched from the EIA API v2 (mandatory FERC Order 830 reporting). The
fetcher paginates 5,000 rows/page and skips if the file already exists.

**Integration — key decisions:**
- **Timezone:** ORNL and the EIA "hourly" TVA data are both UTC → convert both
  to Eastern before joining (verified: 0/120 unmatched rows; TVA solar now peaks
  at 14:00 ET).
- **Active classification:** GPU total > 250W = running a job (V100s idle ~180W).
- **Aggregation:** minute → per-node hourly → cluster hourly (two stages).
- **Carbon intensity:** `CI = Σ(generation × IPCC_AR5_factor) / total_generation`.
- **Anomalies:** negatives clipped to 0 (pumped hydro, sensor faults); nulls filled
  group-wise; raw never modified.
- **Shiftable energy:** 30% of active energy (central), plus 20% and 40% sensitivity.

### Phase 2 — Descriptive EDA

Three layers — demand, supply, integrated. **The headline finding:** the grid's
clean window *moves unpredictably*. Hour-of-day CI averaged over 4 years spans only
~9 gCO₂/kWh (looks flat), but *within a single day* the range averages 51 gCO₂/kWh.
The most-frequent cleanest hour (05:00) is optimal on only 10.0% of days — so a fixed
"always run at X" rule misses the clean window 90.0% of the time. **This proves
forecasting is necessary.**

### Phase 3 — Predictive Forecasting

Forecast CI 48 hours ahead. Seven models benchmarked with **rolling-origin
evaluation** (122 origins across a 4-month held-out test set), scored on MAE / RMSE /
MAPE:

| Model | MAE | Verdict |
|-------|-----|---------|
| **XGBoost** | **18.48** | Selected — best, beats naive by 4.1% |
| Naive (24h) | 19.28 | Strong baseline (CI is daily-periodic) |
| SARIMA | 20.63 | Worse than naive |
| Prophet | 30.39 | Non-autoregressive |
| Random Forest* | 19.16 | Marginally beats naive |
| k-NN (k=15)* | 23.46 | Worse than naive |
| Linear Regression* | 52.64 | Worst |

\* Not re-run after the UTC/Eastern alignment and feature-leakage fixes: no script
or notebook in the project produces `forecast_comparison_all.csv`, so these three
figures pre-date the fixes. The first four rows come from Notebook 04.

A per-fuel ("decomposed") XGBoost variant reached MAE 18.63 on TVA (+0.8%, slightly
worse) and cut CAISO error from 26.30 to 25.84 (−1.7%), see `scripts/run_decomposed_forecast.py`
and `scripts/run_cross_grid_comparison.py`.

XGBoost is ~24% better than naive at short horizons (h+1–6), where SARIMA is
marginally better still; all models converge to naive by h+48. Feature importance confirms recent CI lags dominate.

### Phase 4 — Prescriptive Optimisation

Greedy, LP (PuLP/CBC) and carbon-blind job schedulers, plus a fleet load-shifting
LP. Savings hierarchy: **318 tCO₂/yr** unconstrained → **70** capacity-aware →
**~45** realistic with forecast error. A day-ahead plan captures almost nothing on
the 5 snapshot days, because the clean window moves from day to day. Re-planning
every hour with a direct multi-horizon XGBoost forecast fixes most of this: chosen
on a 2021–22 validation year, it captures 63% of the hindsight saving on 121
held-out days (2022-09 to 2022-12) and loses carbon on 7% of them, against 25%
for the original day-ahead XGBoost. See `scripts/evaluate_scheduling_forecasts.py`. Cost is added via a
Time-of-Use tariff (`pricing.py`) and a carbon/cost weight.

### Phase 5 — Delivery

Streamlit dashboard (`app/main.py`) with an Operations Manager view (48h forecast,
job scheduler, carbon/cost slider) and a CSRD Compliance view. See `DEPLOY.md`.

---

## 8. Configuration Reference

All in `config/settings.py`:

| Setting | Value | Meaning |
|---------|-------|---------|
| `TOTAL_NODES` | 4626 | Summit cluster size |
| `GPU_ACTIVE_THRESHOLD_W` | 250 | Total GPU W above which a node is "active" |
| `SHIFTABLE_FRACTION` | 0.30 | Central flexible-workload assumption |
| `SHIFTABLE_LOW / HIGH` | 0.20 / 0.40 | Sensitivity bounds |
| `EMISSION_FACTORS` | dict | IPCC AR5 gCO₂/kWh per fuel |
| `FACILITY_TIMEZONE` | America/New_York | For ORNL UTC→Eastern conversion |
| `EIA_API_KEY` | from `.env` | EIA credential |

Emission factors: Coal 1000 · Gas 450 · Oil 800 · Nuclear/Solar/Hydro/Wind 0 · Other 500.

---

## 9. Outputs Reference

`data/processed/`:

| File | Rows | Description |
|------|------|-------------|
| `demand_engineered.csv` | 120 | Hourly cluster power, utilisation, shiftable energy |
| `supply_engineered.csv` | 35,060 | Hourly carbon intensity, fuel mix, features |
| `integrated.csv` | 120 | Baseline vs optimised carbon, all flex scenarios |
| `features_for_forecasting.csv` | 35,060 | 27 engineered model features |
| `forecast_comparison.csv` | 4 | Model MAE/RMSE/MAPE table (core models) |
| `forecast_comparison_all.csv` | 7 | All seven models |
| `cost_carbon_tradeoff.csv` | 9 | Carbon vs cost weight sweep (Pareto) |
| `cross_grid_comparison_summary.csv` | 4 | TVA vs CAISO, aggregate vs decomposed |
| `*.png` | 40+ | All EDA, forecasting and optimisation charts |

Chart prefixes: `eda_*` (Phase 2), `fc_*` (Phase 3), `opt_*` (Phase 4).

---

## 10. Key Numbers

| Metric | Value |
|--------|-------|
| Mean TVA carbon intensity | 283 gCO₂/kWh (range 76–500) |
| Low-carbon grid share | 56.3% |
| Mean cluster utilisation | 76.5% |
| Total shiftable energy (5 days, 30%) | 148,785 kWh |
| Carbon saved (5 days) | 4,351.7 kg → 2.75% reduction |
| Unconstrained annual potential | 318 tCO₂/year (30% flex; range 212–424) |
| Capacity-aware ceiling | 70 tCO₂/year |
| **Realistic, forecast-driven saving** | **~45 tCO₂/year** (70 × 63% held-out capture) |
| Forecast accuracy (XGBoost) | MAE 18.48 gCO₂/kWh |
| Hardware cost | €0 |

> The annual figures are **projections** (mean daily saving × 365) extrapolated from
> 5 snapshot days, not a measured total.

---

## 11. Troubleshooting

| Symptom | Fix |
|---------|-----|
| `ModuleNotFoundError: config` | Run from project root, or ensure `sys.path` includes root (notebooks handle this automatically) |
| `XGBoostError: libomp` (macOS) | Apply the `install_name_tool` fix in §3 |
| `EIA_API_KEY not found` | Add it to `.env` |
| Supply CSV missing | Run Notebook 01 §3 to fetch from EIA |
| Pipeline says "SKIP" | Output already exists — use `--force` to re-run |
| Notebook `mticker not defined` | Already fixed; ensure imports are in the setup cell |

---

## 12. Status and Future Work

| Phase | Scope | Status |
|-------|-------|--------|
| **Phase 4 — Prescriptive Optimisation** | Greedy heuristic + Linear Programming (PuLP/CBC) to place jobs in forecast clean windows under node & deadline constraints | Complete |
| **Phase 5 — Delivery** | Streamlit dashboard: Operations Manager view + CSRD Compliance view, job scheduler widget, audit exports | Complete |
| **Spatial shifting** | Compare TVA vs another US grid (CAISO) | Done as a forecasting comparison; cross-regional savings not yet modelled |

All five phases (acquisition → integration → descriptive → predictive →
prescriptive → delivery) are **built and validated**. Future work: shape-aware
and probabilistic forecasting, stochastic/robust optimisation, live SLURM/PBS
integration, and a continuous facility power trace to replace the five snapshot days.
