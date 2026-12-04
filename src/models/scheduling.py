"""
Forecast-driven load shifting, evaluated on what matters for scheduling.

Phase 3 chose forecasters by MAE, but a scheduler cares about something else:
whether the forecast puts the clean hours in the right place. This module
provides the pieces to measure and improve that:

  • DirectForecaster     — one XGBoost model per lead time h = 1..H, trained to
                           predict CI h hours ahead directly. Unlike the
                           recursive model (which feeds its own predictions back
                           and flattens out), each horizon keeps its own daily
                           shape.
  • plan_day_ahead()     — decide the whole day's shifting once, at the start of
                           the window (the Phase 4 approach).
  • plan_receding()      — re-plan every hour with the latest data and commit
                           only the current hour (model-predictive control). It
                           leans on short horizons, where forecasts are best.
  • shift_penalty        — a margin (gCO₂/kWh) a deferral must beat before
                           energy is moved, so forecast noise alone does not
                           trigger shifts that end up costing carbon.

All plans are scored on the ACTUAL carbon intensity. Energy may only be
deferred (never advanced), by at most `max_delay` hours and within the window,
subject to the hourly capacity limit — the same rules as optimize_load_shift().
"""

from dataclasses import dataclass
from typing import Callable, List, Optional

import numpy as np
import pandas as pd
from scipy.optimize import linprog
from scipy.sparse import lil_matrix

from src.models.features import get_feature_columns
from src.models.optimizer import CLUSTER_CAPACITY_KWH

TARGET = "carbon_intensity_gCO2_per_kWh"


# ── Transportation LP (HiGHS) ─────────────────────────────────────────────────

@dataclass
class _Item:
    amount: float      # kWh still to place
    origin: int        # hour the energy was originally scheduled
    deadline: int      # last hour it may run


def _solve_allocation(items: List[_Item], start: int, cost: np.ndarray,
                      cap_left: np.ndarray, shift_penalty: float) -> Optional[np.ndarray]:
    """
    Allocate each item's energy to hours start..deadline minimising
    Σ x·(cost + penalty·[deferred]) subject to hourly capacity.
    `cost` and `cap_left` are indexed by absolute hour. Returns x[item, hour]
    (absolute hours) or None if infeasible.
    """
    H = len(cost)
    var_idx = []
    for i, it in enumerate(items):
        # energy may only be deferred: never before its origin hour (or now)
        for d in range(max(start, it.origin), min(it.deadline, H - 1) + 1):
            var_idx.append((i, d))
    if not var_idx:
        return np.zeros((len(items), H))
    n = len(var_idx)
    # deferral penalty: charged on any hour later than the earliest allowed one
    c = np.array([cost[d] + (shift_penalty if d != max(items[i].origin, start) else 0.0)
                  for (i, d) in var_idx])
    A_eq = lil_matrix((len(items), n))
    A_ub = lil_matrix((H, n))
    for k, (i, d) in enumerate(var_idx):
        A_eq[i, k] = 1.0
        A_ub[d, k] = 1.0
    b_eq = np.array([it.amount for it in items])
    res = linprog(c, A_ub=A_ub.tocsr(), b_ub=np.maximum(cap_left, 0.0),
                  A_eq=A_eq.tocsr(), b_eq=b_eq, bounds=(0, None), method="highs")
    if res.status != 0:
        return None
    x = np.zeros((len(items), H))
    for k, (i, d) in enumerate(var_idx):
        x[i, d] = res.x[k]
    return x


# ── Planners ──────────────────────────────────────────────────────────────────

@dataclass
class PlanResult:
    baseline_g: float
    scheduled_g: float

    @property
    def saved_g(self) -> float:
        return self.baseline_g - self.scheduled_g


def plan_day_ahead(shiftable: np.ndarray, fixed: np.ndarray, forecast: np.ndarray,
                   actual: np.ndarray, capacity: float = CLUSTER_CAPACITY_KWH,
                   max_delay: int = 12, shift_penalty: float = 0.0) -> PlanResult:
    """Decide all shifting once using `forecast` (24 values), score on `actual`."""
    H = len(shiftable)
    baseline = float(np.sum((fixed + shiftable) * actual))
    items = [_Item(float(shiftable[s]), s, min(s + max_delay, H - 1)) for s in range(H)]
    x = _solve_allocation(items, 0, np.asarray(forecast, float),
                          capacity - fixed, shift_penalty)
    if x is None:
        return PlanResult(baseline, baseline)
    run = x.sum(axis=0)
    return PlanResult(baseline, float(np.sum((fixed + run) * actual)))


def plan_receding(shiftable: np.ndarray, fixed: np.ndarray,
                  forecast_at: Callable[[int], np.ndarray], actual: np.ndarray,
                  capacity: float = CLUSTER_CAPACITY_KWH, max_delay: int = 12,
                  shift_penalty: float = 0.0) -> PlanResult:
    """
    Re-plan every hour. At hour t the planner knows the actual CI up to t-1 and
    calls forecast_at(t) for hours t..H-1 (length H-t). It solves the remaining
    allocation, runs only what lands on hour t, and carries the rest forward.
    """
    H = len(shiftable)
    baseline = float(np.sum((fixed + shiftable) * actual))
    pending: List[_Item] = []
    run = np.zeros(H)
    for t in range(H):
        if shiftable[t] > 0:
            pending.append(_Item(float(shiftable[t]), t, min(t + max_delay, H - 1)))
        # Later arrivals are part of the known workload (as in day-ahead
        # planning): include them so today's deferrals leave them capacity.
        future = [_Item(float(shiftable[d]), d, min(d + max_delay, H - 1))
                  for d in range(t + 1, H) if shiftable[d] > 0]
        fc = np.zeros(H)
        fc[t:] = forecast_at(t)
        x = _solve_allocation(pending + future, t, fc, capacity - fixed, shift_penalty)
        if x is None:
            # Infeasible: run whatever is due now (even above capacity) and
            # keep the rest pending. Energy is never dropped.
            now = np.array([it.amount if it.deadline <= t else 0.0 for it in pending])
        else:
            now = x[:len(pending), t]
        if t == H - 1:                      # end of window: everything left runs now
            now = np.array([it.amount for it in pending])
        run[t] = now.sum()
        for it, a in zip(pending, now, strict=True):
            it.amount -= a
        pending = [it for it in pending if it.amount > 1e-6]
    if not np.isclose(run.sum(), shiftable.sum(), rtol=1e-6, atol=1e-3):
        raise AssertionError("receding-horizon plan lost or created energy")
    return PlanResult(baseline, float(np.sum((fixed + run) * actual)))


# ── Direct multi-horizon forecaster ───────────────────────────────────────────

class DirectForecaster:
    """
    One XGBoost regressor per lead time. Row r of the feature table holds only
    information available once hour r-1 is observed, so the model for lead h
    maps features[r] -> CI[r + h - 1]. Predicting from row r therefore gives a
    forecast for hours r .. r+H-1 made with data up to r-1 (no leakage).
    """

    name = "Direct XGBoost"

    def __init__(self, horizon: int = 24, n_estimators: int = 300, max_depth: int = 6,
                 learning_rate: float = 0.05):
        self.horizon = horizon
        self.params = dict(n_estimators=n_estimators, max_depth=max_depth,
                           learning_rate=learning_rate, subsample=0.8,
                           colsample_bytree=0.8, random_state=42, n_jobs=-1)
        self.models = []
        self.feat_cols: List[str] = []

    def fit(self, feat: pd.DataFrame, cutoff) -> "DirectForecaster":
        """Train on rows whose TARGET hour is before `cutoff` (no peeking past it)."""
        from xgboost import XGBRegressor

        feat = feat.sort_values("datetime").reset_index(drop=True)
        self.feat_cols = get_feature_columns(feat)
        cutoff = pd.Timestamp(cutoff)
        self.models = []
        for h in range(1, self.horizon + 1):
            y = feat[TARGET].shift(-(h - 1))
            target_time = feat["datetime"].shift(-(h - 1))
            ok = feat[self.feat_cols].notna().all(axis=1) & y.notna() & (target_time < cutoff)
            m = XGBRegressor(**self.params)
            m.fit(feat.loc[ok, self.feat_cols], y[ok])
            self.models.append(m)
        return self

    def predict_matrix(self, feat: pd.DataFrame) -> np.ndarray:
        """P[r, h-1] = forecast of CI at row r+h-1 made from row r's features."""
        X = feat[self.feat_cols]
        return np.column_stack([m.predict(X) for m in self.models])
