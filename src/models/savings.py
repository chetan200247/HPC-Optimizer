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
  3. Realistic forecast-driven — the capacity-aware ceiling × the capture rate
     of the best forecasting strategy on held-out data (hourly re-planning with
     a direct multi-horizon XGBoost; see scripts/evaluate_scheduling_forecasts.py,
     which writes data/processed/scheduling_strategy.json). The original
     day-ahead "yesterday's profile" result on the 5 snapshots is kept as
     `realistic_dayahead_tco2` for comparison.

Each snapshot window is the 24 contiguous Eastern hours an ORNL file covers
(19:00/20:00 the previous evening onward), so arrays are ordered by
`local_hour`, never by hour-of-day — sorting by hour-of-day would splice two
different calendar days together.
"""

import json
from pathlib import Path
from typing import Dict, Optional, Tuple

import numpy as np
import pandas as pd

from src.models.optimizer import optimize_load_shift

TARGET = "carbon_intensity_gCO2_per_kWh"
MAX_DELAY_H = 12
STRATEGY_FILE = Path(__file__).resolve().parents[2] / "data" / "processed" / "scheduling_strategy.json"


def load_strategy_result(path: Path = STRATEGY_FILE) -> Optional[dict]:
    """The scheduling-forecast backtest result, or None if it has not been run."""
    try:
        with open(path) as fh:
            return json.load(fh)
    except FileNotFoundError:
        return None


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
    ceiling = float(detail["hindsight_saved_kg"].sum() / n * 365 / 1000)
    dayahead = float(detail["forecast_saved_kg"].sum() / n * 365 / 1000)
    strat = load_strategy_result()
    if strat is not None:
        realistic = ceiling * strat["test_capture_pct_of_hindsight"] / 100
        method = f'{strat["chosen_strategy"]} (held-out capture {strat["test_capture_pct_of_hindsight"]:.0f}%)'
    else:
        realistic, method = dayahead, "Day-ahead · yesterday's profile (5 snapshot days)"
    return {
        "unconstrained_tco2": float(integ["projected_annual_saving_tCO2"].iloc[0]),
        "ceiling_tco2": ceiling,
        "realistic_tco2": realistic,
        "realistic_method": method,
        "realistic_dayahead_tco2": dayahead,
        "detail": detail,
    }
