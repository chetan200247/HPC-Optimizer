"""
Which forecast actually saves carbon when it drives the scheduler?

Phase 3 ranked forecasters by MAE; Phase 4 found the realistic saving was ≈ 0.
This script evaluates forecasting STRATEGIES by the carbon they save when used
for load shifting, over hundreds of days rather than 5, and picks one without
peeking at the test data:

  Strategies   day-ahead or hourly re-planning (receding horizon), each driven
               by: yesterday's profile (persistence), the recursive XGBoost
               from Phase 3, or a direct multi-horizon XGBoost.
  Safety margin `shift_penalty` (gCO₂/kWh) a deferral must beat; tuned.

  Validation   2021-09-01 → 2022-08-31, models trained on data before it.
               Used to choose the strategy and its margin.
  Test         2022-09-01 → 2022-12-31 (the Phase 3 hold-out), models
               trained on data before it. Reported, never tuned on.
  Snapshots    the 5 ORNL days with their real demand; models trained on data
               before each window. Feeds the dashboard's realistic level.

Backtest days use a representative workload: the mean hourly fixed/shiftable
energy of the 5 ORNL snapshot days, on 24-hour windows starting at 19:00
Eastern — the same layout as the snapshots (each ORNL file is one UTC day).

Realistic annual saving = the snapshots' capacity-aware hindsight ceiling ×
the chosen strategy's capture rate on the held-out test period. Five days are
too few to measure forecast-driven savings directly (3 of the 5 had the clean
window flip overnight); the direct 5-day result is still reported as a check.

Usage (from project root, after the pipeline and features are built):
    python scripts/evaluate_scheduling_forecasts.py
"""

import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from src.models.forecaster import XGBoostForecaster                     # noqa: E402
from src.models.savings import day_window_arrays                         # noqa: E402
from src.models.scheduling import DirectForecaster, plan_day_ahead, plan_receding  # noqa: E402

PROC = ROOT / "data" / "processed"
TARGET = "carbon_intensity_gCO2_per_kWh"
H = 24
WINDOW_START_HOUR = 19        # matches the ORNL snapshot windows (Eastern time)
PENALTIES = [0.0, 5.0, 10.0, 20.0, 40.0]
PERIODS = {
    "validation": ("2021-09-01", "2022-09-01"),
    "test": ("2022-09-01", "2023-01-01"),
}


def load():
    feat = pd.read_csv(PROC / "features_for_forecasting.csv", parse_dates=["datetime"])
    feat = feat.sort_values("datetime").reset_index(drop=True)
    integ = pd.read_csv(PROC / "integrated.csv", parse_dates=["local_hour"])
    return feat, integ


def representative_workload(integ):
    """Mean hourly workload of the snapshots, in window order (19:00 first)."""
    g = integ.groupby("hour_of_day")
    order = [(WINDOW_START_HOUR + k) % 24 for k in range(H)]
    shiftable = g["shiftable_energy_kWh"].mean().reindex(order).values
    fixed = (g["active_energy_kWh"].mean() - g["shiftable_energy_kWh"].mean()).reindex(order).values
    return shiftable, fixed


def day_starts(feat, start, end):
    """Row positions of window starts whose next 24 rows are 24 contiguous hours."""
    dt = feat["datetime"]
    rows = feat.index[(dt >= start) & (dt < end) & (dt.dt.hour == WINDOW_START_HOUR)]
    out = []
    for r in rows:
        if r < 168 or r + H > len(feat):
            continue
        w = dt.iloc[r:r + H]
        if (w.diff().dropna() == pd.Timedelta(hours=1)).all():
            out.append(r)
    return out


def strategy_forecasts(name, ci, P, recursive_fc):
    """Return (mode, forecast_at) builders for a window starting at row r0."""
    def persist(r0):
        return lambda t: ci[r0 + t - 24: r0 + H - 24]

    def direct(r0):
        return lambda t: P[r0 + t][: H - t]

    builders = {
        "Day-ahead · yesterday's profile": ("day", lambda r0: ci[r0 - 24: r0]),
        "Day-ahead · recursive XGBoost":   ("day", lambda r0: recursive_fc(r0)),
        "Day-ahead · direct XGBoost":      ("day", lambda r0: P[r0][:H]),
        "Hourly re-plan · yesterday's profile": ("mpc", persist),
        "Hourly re-plan · direct XGBoost":      ("mpc", direct),
    }
    return builders[name]


STRATEGIES = ["Day-ahead · yesterday's profile", "Day-ahead · recursive XGBoost",
              "Day-ahead · direct XGBoost", "Hourly re-plan · yesterday's profile",
              "Hourly re-plan · direct XGBoost"]


def run_window(mode, fc_builder, r0, sh, fx, actual, penalty):
    if mode == "day":
        return plan_day_ahead(sh, fx, fc_builder(r0), actual, shift_penalty=penalty)
    return plan_receding(sh, fx, fc_builder(r0), actual, shift_penalty=penalty)


def evaluate_period(feat, label, start, end, sh, fx, penalties):
    ci = feat[TARGET].values
    t0 = time.time()
    direct = DirectForecaster(horizon=H).fit(feat, cutoff=start)
    rows = day_starts(feat, start, end)
    lo, hi = rows[0], rows[-1] + H
    P = np.full((len(feat), H), np.nan)
    P[lo:hi] = direct.predict_matrix(feat.iloc[lo:hi])
    rec = XGBoostForecaster().fit(feat[feat["datetime"] < pd.Timestamp(start)])
    rec_cache = {}

    def recursive_fc(r0):
        if r0 not in rec_cache:
            rec_cache[r0] = rec.forecast(feat.iloc[:r0], horizon=H)
        return rec_cache[r0]

    print(f"[{label}] models fitted in {time.time() - t0:.0f}s · {len(rows)} days")
    records = []
    for r0 in rows:
        actual = ci[r0:r0 + H]
        hind = plan_day_ahead(sh, fx, actual, actual).saved_g
        records.append({"period": label, "day": feat["datetime"].iloc[r0].date(),
                        "strategy": "Hindsight (perfect forecast)", "penalty": 0.0, "saved_g": hind})
        for name in STRATEGIES:
            mode, builder = strategy_forecasts(name, ci, P, recursive_fc)
            for pen in penalties:
                res = run_window(mode, builder, r0, sh, fx, actual, pen)
                records.append({"period": label, "day": feat["datetime"].iloc[r0].date(),
                                "strategy": name, "penalty": pen, "saved_g": res.saved_g})
    print(f"[{label}] done in {time.time() - t0:.0f}s")
    return pd.DataFrame(records)


def summarise(df):
    hind = df[df["strategy"].str.startswith("Hindsight")].groupby("period")["saved_g"].sum()
    g = df.groupby(["period", "strategy", "penalty"])["saved_g"]
    out = g.agg(saved_kg=lambda s: s.sum() / 1e3,
                kg_per_day=lambda s: s.mean() / 1e3,
                days_worse_than_doing_nothing=lambda s: (s < -1e-6).mean() * 100).reset_index()
    out["capture_pct_of_hindsight"] = [r.saved_kg * 1e3 / hind[r.period] * 100 for r in out.itertuples()]
    return out.round(2)


def snapshot_results(feat, integ, strategy, penalty):
    """Run the chosen strategy (and baselines) on the 5 real snapshot days."""
    ci = feat[TARGET].values
    rows = []
    for day in sorted(integ["snapshot_date"].unique()):
        sh, fx, actual, start = day_window_arrays(integ, day)
        r0 = int(feat.index[feat["datetime"] == start][0])
        assert np.allclose(ci[r0:r0 + H], actual), "snapshot window misaligned with feature table"
        direct = DirectForecaster(horizon=H).fit(feat, cutoff=start)
        P = np.full((len(feat), H), np.nan)
        P[r0:r0 + H] = direct.predict_matrix(feat.iloc[r0:r0 + H])
        rec = XGBoostForecaster().fit(feat[feat["datetime"] < start])
        rec_fc = rec.forecast(feat.iloc[:r0], horizon=H)
        row = {"day": day, "Hindsight (perfect forecast)": plan_day_ahead(sh, fx, actual, actual).saved_g / 1e3}
        for name in STRATEGIES:
            mode, builder = strategy_forecasts(name, ci, P, lambda _r, f=rec_fc: f)
            pen = penalty if name == strategy else 0.0
            row[name] = run_window(mode, builder, r0, sh, fx, actual, pen).saved_g / 1e3
        rows.append(row)
        print(f"[snapshots] {day} done")
    return pd.DataFrame(rows).set_index("day")


def main():
    feat, integ = load()
    sh, fx = representative_workload(integ)

    val = evaluate_period(feat, "validation", *PERIODS["validation"], sh, fx, PENALTIES)
    val_sum = summarise(val)
    cand = val_sum[~val_sum["strategy"].str.startswith("Hindsight")]
    best = cand.sort_values("saved_kg", ascending=False).iloc[0]
    strategy, penalty = best["strategy"], float(best["penalty"])
    print(f"\nChosen on validation: {strategy} with a {penalty:g} gCO₂/kWh margin")

    # each strategy at its own validation-best margin, reported on the test period
    best_pen = cand.loc[cand.groupby("strategy")["saved_kg"].idxmax(), ["strategy", "penalty"]]
    test = evaluate_period(feat, "test", *PERIODS["test"], sh, fx, sorted(best_pen["penalty"].unique()))
    test = test.merge(best_pen, on=["strategy", "penalty"], how="inner").pipe(
        lambda d: pd.concat([d, test[test["strategy"].str.startswith("Hindsight")]]))
    test_sum = summarise(test)

    snaps = snapshot_results(feat, integ, strategy, penalty)
    n = len(snaps)
    ceiling = snaps["Hindsight (perfect forecast)"].sum() / n * 365 / 1000
    pick = test_sum[test_sum["strategy"] == strategy].iloc[0]
    capture = float(pick["capture_pct_of_hindsight"])
    result = {
        "chosen_strategy": strategy,
        "shift_penalty_gco2_per_kwh": penalty,
        "capacity_aware_ceiling_tco2_per_year": round(ceiling, 1),
        "test_capture_pct_of_hindsight": capture,
        "test_days_worse_than_doing_nothing_pct": float(pick["days_worse_than_doing_nothing"]),
        "realistic_tco2_per_year": round(ceiling * capture / 100, 1),
        "snapshot_direct_tco2_per_year": round(snaps[strategy].sum() / n * 365 / 1000, 1),
        "note": "realistic = 5-snapshot capacity-aware ceiling x held-out capture rate "
                "(2022-09 to 2022-12, 121 days). Strategy and margin chosen on the "
                "2021-09 to 2022-08 validation year. snapshot_direct is the raw 5-day "
                "projection, kept as a small-sample check.",
    }

    pd.concat([val_sum, test_sum]).to_csv(PROC / "scheduling_backtest_summary.csv", index=False)
    pd.concat([val, test]).to_csv(PROC / "scheduling_backtest_daily.csv", index=False)
    snaps.round(1).to_csv(PROC / "scheduling_snapshot_results.csv")
    with open(PROC / "scheduling_strategy.json", "w") as fh:
        json.dump(result, fh, indent=2)

    pd.set_option("display.width", 160)
    print("\n=== Validation (choose here) ===")
    print(val_sum.sort_values("saved_kg", ascending=False).head(12).to_string(index=False))
    print("\n=== Test (each strategy at its validation-best margin) ===")
    print(test_sum.sort_values("saved_kg", ascending=False).to_string(index=False))
    print("\n=== 5 ORNL snapshot days (kg saved) ===")
    print(snaps.round(1).to_string())
    print("\n", json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
