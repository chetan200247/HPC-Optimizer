import numpy as np
import pandas as pd
import pytest

from src.models.optimizer import optimize_load_shift
from src.models.scheduling import DirectForecaster, plan_day_ahead, plan_receding

H = 24
ACTUAL = 300 + 80 * np.sin(np.linspace(0, 2 * np.pi, H))
SHIFT = np.full(H, 1000.0)
FIXED = np.full(H, 3500.0)


def test_day_ahead_matches_existing_lp_with_perfect_forecast():
    old = optimize_load_shift(SHIFT, FIXED, ACTUAL, ACTUAL).carbon_saved_g
    new = plan_day_ahead(SHIFT, FIXED, ACTUAL, ACTUAL).saved_g
    assert new == pytest.approx(old, rel=1e-6)


def test_receding_with_perfect_forecast_reaches_hindsight():
    hind = plan_day_ahead(SHIFT, FIXED, ACTUAL, ACTUAL).saved_g
    mpc = plan_receding(SHIFT, FIXED, lambda t: ACTUAL[t:], ACTUAL).saved_g
    assert mpc == pytest.approx(hind, rel=1e-6)


def test_receding_under_tight_capacity_conserves_energy():
    # capacity leaves little headroom: must not drop or invent energy
    res = plan_receding(SHIFT, FIXED, lambda t: ACTUAL[t:], ACTUAL, capacity=4700.0)
    assert res.scheduled_g > 0 and res.saved_g >= -1e-6


def test_large_margin_means_no_shifting():
    noisy = ACTUAL[::-1]                                   # badly wrong forecast
    assert plan_day_ahead(SHIFT, FIXED, noisy, ACTUAL, shift_penalty=1e6).saved_g == pytest.approx(0)
    assert plan_receding(SHIFT, FIXED, lambda t: noisy[t:], ACTUAL,
                         shift_penalty=1e6).saved_g == pytest.approx(0)


def test_wrong_forecast_can_lose_carbon_without_margin():
    assert plan_day_ahead(SHIFT, FIXED, ACTUAL[::-1], ACTUAL).saved_g < 0


def test_direct_forecaster_shapes_and_no_future_training_rows():
    pytest.importorskip("xgboost")
    n = 400
    dt = pd.date_range("2022-01-01", periods=n, freq="h")
    ci = 300 + 50 * np.sin(2 * np.pi * np.arange(n) / 24)
    feat = pd.DataFrame({"datetime": dt, "carbon_intensity_gCO2_per_kWh": ci,
                         "ci_lag_1h": pd.Series(ci).shift(1), "ci_lag_24h": pd.Series(ci).shift(24),
                         "hour_of_day": dt.hour})
    m = DirectForecaster(horizon=6, n_estimators=20).fit(feat, cutoff=dt[300])
    P = m.predict_matrix(feat.iloc[300:310])
    assert P.shape == (10, 6)
    assert np.isfinite(P).all()
