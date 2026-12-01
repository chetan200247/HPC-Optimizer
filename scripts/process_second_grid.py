"""
Process CISO (California ISO) raw generation-by-fuel data into the same
engineered "supply" schema as TVA's supply_engineered.csv — same columns,
same carbon-intensity formula, same emission factors — so every downstream
model (aggregate XGBoost via src/models, decomposed per-fuel via
run_decomposed_forecast.py's helpers) can be reused unmodified.

Mirrors src/data/supply_processor.py's logic. Kept as a separate script
(rather than parametrising that TVA-specific module in place) so the
existing, already-verified TVA pipeline is never at risk of being touched.

EIA's fuel-type-data endpoint with frequency="hourly" reports periods in
UTC (verified: CAISO solar output peaks at 19–20h in the raw file, i.e.
noon Pacific). So — exactly as for TVA — the period column is converted
from UTC to the grid's local prevailing time (Pacific for CAISO) and stored
as a naive local datetime.

Usage (from project root):
    python scripts/process_second_grid.py
"""

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from config.settings import EMISSION_FACTORS, CLEAN_FUELS, FOSSIL_FUELS, ALL_FUELS  # noqa: E402

GRID_TIMEZONE = "America/Los_Angeles"   # CAISO local prevailing time

RAW = ROOT / "data" / "raw" / "supply_ciso_all_years.csv"
OUT = ROOT / "data" / "processed" / "supply_ciso_engineered.csv"

_SEASON_MAP = {
    12: "Winter", 1: "Winter",  2: "Winter",
     3: "Spring", 4: "Spring",  5: "Spring",
     6: "Summer", 7: "Summer",  8: "Summer",
     9: "Autumn", 10: "Autumn", 11: "Autumn",
}


def clean_and_pivot(df: pd.DataFrame) -> pd.DataFrame:
    df["datetime"] = (pd.to_datetime(df["period"], format="%Y-%m-%dT%H", utc=True)
                      .dt.tz_convert(GRID_TIMEZONE).dt.tz_localize(None))
    df["value"] = df["value"].clip(lower=0)
    df = df.sort_values(["fueltype", "datetime"])
    df["value"] = df.groupby("fueltype")["value"].transform(lambda s: s.ffill().bfill())

    # DST fall-back maps two UTC hours onto one local hour — average them.
    wide = df.pivot_table(index="datetime", columns="fueltype", values="value",
                          aggfunc="mean").reset_index()
    wide.columns.name = None

    for fuel in ALL_FUELS:
        if fuel not in wide.columns:
            print(f"  WARNING: fuel '{fuel}' missing from CISO data — filled with 0")
            wide[fuel] = 0.0

    remaining_nulls = wide[ALL_FUELS].isnull().sum().sum()
    if remaining_nulls > 0:
        print(f"  {remaining_nulls} null values remain after pivot — filled with 0")
        wide[ALL_FUELS] = wide[ALL_FUELS].fillna(0.0)

    return wide


def compute_carbon_intensity(df: pd.DataFrame) -> pd.DataFrame:
    df["total_generation_MWh"] = df[ALL_FUELS].sum(axis=1)
    weighted_emissions = sum(df[fuel] * ef for fuel, ef in EMISSION_FACTORS.items())
    df["carbon_intensity_gCO2_per_kWh"] = (weighted_emissions / df["total_generation_MWh"]).round(2)
    df["low_carbon_MWh"] = df[CLEAN_FUELS].sum(axis=1)
    df["fossil_MWh"] = df[FOSSIL_FUELS].sum(axis=1)
    df["low_carbon_share"] = (df["low_carbon_MWh"] / df["total_generation_MWh"]).round(4)
    df["fossil_share"] = (df["fossil_MWh"] / df["total_generation_MWh"]).round(4)
    return df


def add_time_features(df: pd.DataFrame) -> pd.DataFrame:
    dt = df["datetime"]
    df["year"] = dt.dt.year
    df["month"] = dt.dt.month
    df["day"] = dt.dt.day
    df["hour_of_day"] = dt.dt.hour
    df["day_of_week"] = dt.dt.dayofweek
    df["is_weekend"] = (dt.dt.dayofweek >= 5).astype(int)
    df["season"] = dt.dt.month.map(_SEASON_MAP)

    df = df.sort_values("datetime").reset_index(drop=True)
    df["ci_rolling_24h"] = df["carbon_intensity_gCO2_per_kWh"].rolling(24, min_periods=1).mean().round(2)
    df["ci_rolling_7d"] = df["carbon_intensity_gCO2_per_kWh"].rolling(168, min_periods=1).mean().round(2)

    df["date_key"] = dt.dt.date
    day_stats = (df.groupby("date_key")["carbon_intensity_gCO2_per_kWh"]
                .agg(day_min_ci="min", day_max_ci="max").reset_index())
    df = df.merge(day_stats, on="date_key", how="left")
    return df


def main():
    print(f"Loading {RAW} …")
    raw = pd.read_csv(RAW)
    print(f"  Raw shape: {raw.shape[0]:,} rows x {raw.shape[1]} cols")

    wide = clean_and_pivot(raw)
    wide = compute_carbon_intensity(wide)
    wide = add_time_features(wide)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    wide.to_csv(OUT, index=False)

    print(f"\nSaved -> {OUT}  ({len(wide):,} rows)")
    print(f"  Date range   : {wide['datetime'].min()}  ->  {wide['datetime'].max()}")
    print(f"  Mean CI      : {wide['carbon_intensity_gCO2_per_kWh'].mean():.1f} gCO2/kWh")
    print(f"  CI range     : {wide['carbon_intensity_gCO2_per_kWh'].min():.1f} - "
         f"{wide['carbon_intensity_gCO2_per_kWh'].max():.1f} gCO2/kWh")
    print(f"  Avg low-carbon share : {wide['low_carbon_share'].mean():.1%}")
    print(f"  Avg SUN share        : {(wide['SUN'] / wide['total_generation_MWh']).mean():.1%}")


if __name__ == "__main__":
    main()
