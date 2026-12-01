"""
Savings hierarchy — one shared implementation for Notebook 05 and the
dashboard data build, so the reported tCO₂/yr figures are reproducible.

Three levels, each a projection (mean daily saving × 365) from the 5 ORNL
snapshot days:

  1. Unconstrained potential — shift the flexible share of every hour to the
     cleanest hour of the snapshot window, ignoring node capacity
     (integrator.py, `projected_annual_saving_tCO2`).
  2. Capacity-aware ceiling  — load-shift LP under the cluster's capacity
     limit, deciding with the ACTUAL CI (perfect hindsight).
  3. Realistic forecast-driven — the same LP deciding with a day-ahead
     "yesterday's profile" forecast, scored on the actual CI.

Each snapshot window is the 24 contiguous Eastern hours an ORNL file covers
(19:00/20:00 the previous evening onward), so arrays are ordered by
`local_hour`, never by hour-of-day — sorting by hour-of-day would splice two
different calendar days together.
"""

from typing import Dict, Tuple

import numpy as np
import pandas as pd

from src.models.optimizer import optimize_load_shift

TARGET = "carbon_intensity_gCO2_per_kWh"
MAX_DELAY_H = 12


def day_window_arrays(integ: pd.DataFrame, day: str) -> Tuple[np.ndarray, np.ndarray, np.ndarray, pd.Timestamp]:
    """Return (shiftable, fixed, actual_ci, window_start) for one snapshot, in time order."""
    d = integ[integ["snapshot_date"] == day].sort_values("local_hour")
    active = d["active_energy_kWh"].values
    shiftable = d["shiftable_energy_kWh"].values
    start = pd.Timestamp(d["local_hour"].iloc[0])
    return shiftable, active - shiftable, d[TARGET].values, start


def yesterday_profile(supply: pd.DataFrame, window_start: pd.Timestamp, hours: int = 24) -> np.ndarray:
    """Day-ahead forecast: the `hours` observed CI values immediately before the window."""
    s = supply.sort_values("datetime")
    prior = s[s["datetime"] < window_start][TARGET].values
    return prior[-hours:]


def savings_hierarchy(integ: pd.DataFrame, supply: pd.DataFrame) -> Dict[str, float]:
    """Compute the three annualised levels (tCO₂/yr) plus per-day detail."""
    integ = integ.copy()
    integ["local_hour"] = pd.to_datetime(integ["local_hour"])
    supply = supply.copy()
    supply["datetime"] = pd.to_datetime(supply["datetime"])

    days = sorted(integ["snapshot_date"].unique())
    rows = []
    for day in days:
        sh, fx, ca, start = day_window_arrays(integ, day)
        hind = optimize_load_shift(sh, fx, ca, ca, max_delay=MAX_DELAY_H)
        fc = optimize_load_shift(sh, fx, yesterday_profile(supply, start), ca,
                                 max_delay=MAX_DELAY_H)
        rows.append({"day": day,
                     "hindsight_saved_kg": hind.carbon_saved_g / 1000,
                     "forecast_saved_kg": fc.carbon_saved_g / 1000,
                     "shifted_kWh": hind.energy_shifted_kwh,
                     "shiftable_kWh": float(sh.sum())})
    detail = pd.DataFrame(rows).set_index("day")
    n = len(days)
    return {
        "unconstrained_tco2": float(integ["projected_annual_saving_tCO2"].iloc[0]),
        "ceiling_tco2": float(detail["hindsight_saved_kg"].sum() / n * 365 / 1000),
        "realistic_tco2": float(detail["forecast_saved_kg"].sum() / n * 365 / 1000),
        "detail": detail,
    }
