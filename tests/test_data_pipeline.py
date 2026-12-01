import numpy as np
import pandas as pd
import pytest

from config.settings import ALL_FUELS
from src.data import integrator, supply_processor
from src.models.features import _add_rolling_features
from src.models.forecaster import _fuel_lag_provider


def _long_supply(periods_utc):
    """Synthetic EIA-style long table: COL=100, NUC=100, others 0 for each UTC hour."""
    rows = []
    for p in periods_utc:
        for f in ALL_FUELS:
            rows.append({"period": p.strftime("%Y-%m-%dT%H"), "fueltype": f,
                         "value": 100.0 if f in ("COL", "NUC") else 0.0})
    return pd.DataFrame(rows)


def test_supply_periods_converted_from_utc_to_eastern():
    raw = _long_supply(pd.date_range("2022-07-01 18:00", periods=3, freq="h"))
    wide = supply_processor._clean_and_pivot(raw)
    # 18:00 UTC in July (EDT, UTC-4) is 14:00 Eastern
    assert wide["datetime"].iloc[0] == pd.Timestamp("2022-07-01 14:00")


def test_dst_fall_back_hour_is_merged_not_duplicated():
    # 2022-11-06 05:00 and 06:00 UTC are both 01:00 Eastern
    raw = _long_supply(pd.date_range("2022-11-06 04:00", periods=4, freq="h"))
    wide = supply_processor._clean_and_pivot(raw)
    assert not wide["datetime"].duplicated().any()
    assert len(wide) == 3


def test_carbon_intensity_is_generation_weighted():
    raw = _long_supply(pd.date_range("2022-07-01 00:00", periods=2, freq="h"))
    wide = supply_processor._compute_carbon_intensity(supply_processor._clean_and_pivot(raw))
    # half coal (1000 g/kWh), half nuclear (0)
    assert wide["carbon_intensity_gCO2_per_kWh"].tolist() == [500.0, 500.0]


def test_rolling_features_exclude_current_hour():
    df = pd.DataFrame({"carbon_intensity_gCO2_per_kWh": np.arange(200, dtype=float)})
    out = _add_rolling_features(df)
    t = 190
    assert out.loc[t, "ci_rolling_24h"] == pytest.approx(np.arange(t - 24, t).mean())
    assert out.loc[t, "ci_rolling_7d"] == pytest.approx(np.arange(t - 168, t).mean())


def test_fuel_lag_provider_matches_training_feature():
    n = 80
    rng = np.random.default_rng(0)
    df = pd.DataFrame({f: rng.uniform(1, 100, n) for f in ALL_FUELS})
    share = df["NUC"] / df[ALL_FUELS].sum(axis=1)
    df["nuc_share_lag_24h"] = share.shift(24)
    hist = df.iloc[:40]
    provider = _fuel_lag_provider(hist)
    # step h forecasts row 39+h, whose training feature is the share at row 39+h-24
    for h in (1, 12, 24):
        assert provider(h)["nuc_share_lag_24h"] == pytest.approx(df["nuc_share_lag_24h"].iloc[39 + h])
    # beyond 24h the latest observed share is persisted
    assert provider(30)["nuc_share_lag_24h"] == pytest.approx(share.iloc[39])


def test_day_min_ci_uses_the_snapshot_window():
    hours = pd.date_range("2020-01-19 19:00", periods=24, freq="h")
    demand = pd.DataFrame({"local_hour": hours, "snapshot_date": "2020-01-20"})
    ci = np.r_[np.full(5, 100.0), np.full(19, 300.0)]  # cleanest hours on the previous evening
    supply = pd.DataFrame({"datetime": hours, "carbon_intensity_gCO2_per_kWh": ci,
                           "day_min_ci": 999.0, "day_max_ci": 999.0})
    merged = integrator._merge(demand, supply)
    assert (merged["day_min_ci"] == 100.0).all()
    assert (merged["day_max_ci"] == 300.0).all()
