"""
Precompute the small, self-contained data files the Streamlit dashboard reads.

Reads the full processed datasets from data/processed/ and writes compact
aggregates to app/data/ so the deployed app stays tiny and dependency-light.

Usage (from project root):
    python scripts/build_dashboard_data.py
"""

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import build_fuel_mix_daily                       # noqa: E402
from config.settings import TOTAL_NODES           # noqa: E402
from src.models.pricing import price_series       # noqa: E402
from src.models.savings import savings_hierarchy  # noqa: E402

PROC = ROOT / "data" / "processed"
OUT = ROOT / "app" / "data"
OUT.mkdir(parents=True, exist_ok=True)

FUEL_NAMES = {"NUC": "Nuclear", "NG": "Natural Gas", "COL": "Coal", "WAT": "Hydro",
              "SUN": "Solar", "WND": "Wind", "OIL": "Petroleum", "OTH": "Other"}
FUELS = list(FUEL_NAMES)

REPORT_START = "2019-01-01"

# Start of the static 48h demo window shown when the live EIA feed is down
WINDOW_START = "2022-11-23 17:00"


def main():
    integ = pd.read_csv(PROC / "integrated.csv", parse_dates=["local_hour"])
    supply_all = pd.read_csv(PROC / "supply_engineered.csv", parse_dates=["datetime"])
    # Grid-context aggregates cover the 2019–2022 reporting period. The UTC ->
    # Eastern conversion leaves a 5-hour stub on 2018-12-31 that would
    # otherwise appear as its own month/day; the full series (incl. that stub)
    # is still used for the savings hierarchy's day-ahead profiles.
    supply = supply_all[supply_all["datetime"] >= REPORT_START].copy()
    demand = pd.read_csv(PROC / "demand_engineered.csv")

    # 1. integrated (small) — CSRD baseline vs optimised
    integ.to_csv(OUT / "integrated.csv", index=False)

    # 2. Hourly CI profile
    (supply.groupby("hour_of_day")["carbon_intensity_gCO2_per_kWh"]
     .agg(mean="mean", p25=lambda x: x.quantile(.25), p75=lambda x: x.quantile(.75))
     .reset_index().to_csv(OUT / "ci_hourly.csv", index=False))

    # 3. Monthly CI trend
    supply["ym"] = supply["datetime"].dt.to_period("M").astype(str)
    (supply.groupby("ym")["carbon_intensity_gCO2_per_kWh"].mean()
     .reset_index().to_csv(OUT / "ci_monthly.csv", index=False))

    # 4. Fuel mix
    tot = supply[FUELS].sum().sum()
    pd.DataFrame({"fuel": [FUEL_NAMES[f] for f in FUELS],
                  "share": [supply[f].sum() / tot * 100 for f in FUELS]}
                 ).to_csv(OUT / "fuel_mix.csv", index=False)

    # 5. Representative 48h CI window for the ops view (static fallback when the
    #    live EIA feed is unavailable), with the ToU price from pricing.py
    win = (supply[supply["datetime"] >= WINDOW_START]
           [["datetime", "carbon_intensity_gCO2_per_kWh"]].head(48).reset_index(drop=True))
    win.columns = ["datetime", "ci"]
    win["price"] = price_series(win["datetime"])
    win.to_csv(OUT / "forecast_window.csv", index=False)

    # 6. Daily generation by fuel for the CSRD energy-mix drill-down
    build_fuel_mix_daily.main()

    # 7. KPIs — savings hierarchy computed from the data (same code as
    #    Notebook 05), not hard-coded
    hier = savings_hierarchy(integ, supply_all)
    kpis = {
        "mean_ci": round(supply["carbon_intensity_gCO2_per_kWh"].mean(), 1),
        "ci_min": round(supply["carbon_intensity_gCO2_per_kWh"].min(), 1),
        "ci_max": round(supply["carbon_intensity_gCO2_per_kWh"].max(), 1),
        "low_carbon_share": round(supply["low_carbon_share"].mean() * 100, 1),
        "total_baseline_kg_5d": round(integ["baseline_carbon_kg"].sum(), 1),
        "total_saved_kg_5d": round(integ["carbon_saved_kg"].sum(), 1),
        "reduction_pct": round(integ["carbon_saved_kg"].sum() / integ["baseline_carbon_kg"].sum() * 100, 2),
        "annual_unconstrained_tco2": round(hier["unconstrained_tco2"]),
        "annual_ceiling_tco2": round(hier["ceiling_tco2"]),
        "annual_realistic_tco2": round(hier["realistic_tco2"]),
        "realistic_method": hier["realistic_method"],
        "annual_realistic_dayahead_tco2": round(hier["realistic_dayahead_tco2"]),
        "total_nodes": TOTAL_NODES,
        "mean_utilisation_pct": round(demand["utilization_rate"].mean() * 100, 1),
    }
    with open(OUT / "kpis.json", "w") as fh:
        json.dump(kpis, fh, indent=2)

    print(f"Dashboard data written to {OUT}")
    for f in sorted(OUT.iterdir()):
        print(f"  {f.stat().st_size // 1024 or 1}K  {f.name}")


if __name__ == "__main__":
    main()
