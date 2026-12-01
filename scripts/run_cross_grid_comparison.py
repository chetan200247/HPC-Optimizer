"""
Cross-grid validation of the decomposed-forecasting hypothesis: does
per-fuel decomposition help more on a renewables/weather-driven grid (CAISO,
large solar share) than on a baseload-heavy grid (TVA, nuclear/hydro/coal)?

For TVA the aggregate and decomposed results already exist from
run_decomposed_forecast.py — read from its saved summary so the two grids'
numbers are directly comparable to what has been reported. For CAISO both the aggregate
and decomposed models are fit and evaluated FRESH in this script, since
TVA's number cannot be reused for a different grid/dataset.

Reuses, unmodified:
  - src/models/features.build_features / get_feature_columns
  - src/models/forecaster.XGBoostForecaster
  - src/models/evaluation.{time_split, compute_metrics, rolling_origin_eval, TEST_START}
  - scripts/run_decomposed_forecast.{add_calendar_features, add_fuel_features,
    fit_and_evaluate_decomposed}

Usage (from project root, after fetch_second_grid.py and process_second_grid.py):
    python scripts/run_cross_grid_comparison.py
"""

import sys
import warnings
from pathlib import Path

import pandas as pd

warnings.filterwarnings("ignore")

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from config.settings import ALL_FUELS                                       # noqa: E402
from src.models.evaluation import TEST_START, rolling_origin_eval, compute_metrics  # noqa: E402
from src.models.features import build_features         # noqa: E402
from src.models.forecaster import XGBoostForecaster                         # noqa: E402
from run_decomposed_forecast import (                                       # noqa: E402
    add_calendar_features, add_fuel_features, fit_and_evaluate_decomposed,
)

CISO_SUPPLY = ROOT / "data" / "processed" / "supply_ciso_engineered.csv"
OUT_DIR = ROOT / "data" / "processed"



def load_tva_results():
    """TVA aggregate + decomposed results, read from run_decomposed_forecast.py's output."""
    path = OUT_DIR / "decomposed_vs_aggregate_summary.csv"
    if not path.exists():
        raise FileNotFoundError(f"{path} not found — run scripts/run_decomposed_forecast.py first.")
    summ = pd.read_csv(path).set_index("model")
    agg = summ.loc["Aggregate XGBoost (direct CI)"]
    dec = summ.loc["Decomposed (per-fuel XGBoost)"]
    return ({"MAE": float(agg["MAE"]), "RMSE": float(agg["RMSE"]), "MAPE": float(agg["MAPE"])},
            {"MAE": float(dec["MAE"])})


def run_aggregate_benchmark(supply_path: Path, grid_label: str):
    print(f"\n[{grid_label}] Building CI features + fitting aggregate XGBoost …")
    feat_path = OUT_DIR / f"features_{grid_label.lower()}.csv"
    df = build_features(supply_path=supply_path, output_path=feat_path)

    from src.models.evaluation import time_split
    train_df, _ = time_split(df, test_start=TEST_START)

    model = XGBoostForecaster()
    model.fit(train_df)

    results = rolling_origin_eval(model, df, test_start=TEST_START, horizon=48, step=24)
    metrics = compute_metrics(results["actual"], results["predicted"],
                              label=f"Aggregate XGBoost ({grid_label})")
    print(f"  [{grid_label}] Aggregate: MAE={metrics['MAE']:.3f}  RMSE={metrics['RMSE']:.3f}  "
         f"MAPE={metrics['MAPE']:.3f}%  n={metrics['n']}")
    return metrics


def run_decomposed_benchmark(supply_path: Path, grid_label: str):
    print(f"\n[{grid_label}] Fitting 8 per-fuel XGBoost models (decomposed) …")
    df = pd.read_csv(supply_path, parse_dates=["datetime"]).sort_values("datetime").reset_index(drop=True)
    df = add_calendar_features(df)
    for fuel in ALL_FUELS:
        df = add_fuel_features(df, fuel)

    ci_df, decomposed_metrics, fuel_diag_df = fit_and_evaluate_decomposed(
        df, test_start=TEST_START, verbose=True)
    print(f"  [{grid_label}] Decomposed: MAE={decomposed_metrics['MAE']:.3f}  "
         f"RMSE={decomposed_metrics['RMSE']:.3f}  MAPE={decomposed_metrics['MAPE']:.3f}%  "
         f"n={decomposed_metrics['n']}")
    return decomposed_metrics, fuel_diag_df


def main():
    if not CISO_SUPPLY.exists():
        raise FileNotFoundError(
            f"{CISO_SUPPLY} not found — run fetch_second_grid.py then process_second_grid.py first.")

    TVA_AGGREGATE, TVA_DECOMPOSED = load_tva_results()
    ciso_agg = run_aggregate_benchmark(CISO_SUPPLY, "CAISO")
    ciso_dec, ciso_fuel_diag = run_decomposed_benchmark(CISO_SUPPLY, "CAISO")

    tva_delta = (TVA_DECOMPOSED["MAE"] - TVA_AGGREGATE["MAE"]) / TVA_AGGREGATE["MAE"] * 100
    ciso_delta = (ciso_dec["MAE"] - ciso_agg["MAE"]) / ciso_agg["MAE"] * 100

    print("\n" + "=" * 88)
    print("CROSS-GRID RESULT — decomposed vs aggregate CI forecast, two independent grids")
    print("=" * 88)
    print(f"{'Grid':10s} {'Aggregate MAE':>15s} {'Decomposed MAE':>16s} {'Delta':>10s}  Verdict")
    print(f"{'TVA':10s} {TVA_AGGREGATE['MAE']:15.3f} {TVA_DECOMPOSED['MAE']:16.3f} "
         f"{tva_delta:+9.1f}%  {'decomposition BETTER' if tva_delta < 0 else 'decomposition WORSE'}")
    print(f"{'CAISO':10s} {ciso_agg['MAE']:15.3f} {ciso_dec['MAE']:16.3f} "
         f"{ciso_delta:+9.1f}%  {'decomposition BETTER' if ciso_delta < 0 else 'decomposition WORSE'}")

    if ciso_delta < tva_delta:
        print(f"\nDecomposition's advantage is LARGER on CAISO ({ciso_delta:+.1f}%) than on TVA "
             f"({tva_delta:+.1f}%) — consistent with the hypothesis that decomposition helps more "
             f"on a weather-driven, renewables-heavy grid.")
    else:
        print(f"\nDecomposition's advantage is NOT larger on CAISO ({ciso_delta:+.1f}%) than on TVA "
             f"({tva_delta:+.1f}%) — the hypothesis is not supported by this comparison.")

    print("\n--- CAISO per-fuel forecast accuracy (diagnostic) ---")
    print(f"{'Fuel':6s} {'MAE (MWh)':>12s} {'Mean gen (MWh)':>16s} {'MAE % of mean':>15s}")
    for _, row in ciso_fuel_diag.iterrows():
        print(f"{row['fuel']:6s} {row['MAE_MWh']:12.1f} {row['mean_gen_MWh']:16.1f} {row['MAE_pct_of_mean']:14.1f}%")

    summary = pd.DataFrame([
        {"grid": "TVA", "model": "Aggregate", **TVA_AGGREGATE},
        {"grid": "TVA", "model": "Decomposed", "MAE": TVA_DECOMPOSED["MAE"], "RMSE": None, "MAPE": None},
        {"grid": "CAISO", "model": "Aggregate", **ciso_agg},
        {"grid": "CAISO", "model": "Decomposed", **ciso_dec},
    ])
    summary.to_csv(OUT_DIR / "cross_grid_comparison_summary.csv", index=False)
    ciso_fuel_diag.to_csv(OUT_DIR / "ciso_decomposed_per_fuel_accuracy.csv", index=False)
    print(f"\nSaved -> {OUT_DIR}/cross_grid_comparison_summary.csv")
    print(f"Saved -> {OUT_DIR}/ciso_decomposed_per_fuel_accuracy.csv")


if __name__ == "__main__":
    main()
