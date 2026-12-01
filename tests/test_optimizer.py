import numpy as np
import pytest

from src.models.optimizer import (CarbonBlindScheduler, GreedyScheduler, Job, LPScheduler,
                                  joint_greedy_schedule, optimize_load_shift)

# V-shaped 48h forecast: cleanest at hour 23-24
CI = np.r_[np.linspace(400, 100, 24), np.linspace(100, 400, 24)]


def test_greedy_picks_cleanest_window_within_deadline():
    res = GreedyScheduler().schedule_job(Job("a", 1000, 4, 48), CI)
    best = min(range(45), key=lambda t: CI[t:t + 4].mean())
    assert res.start_hour == best
    assert res.carbon_saved_g > 0


def test_greedy_respects_deadline():
    res = GreedyScheduler().schedule_job(Job("a", 1000, 4, 10), CI)
    assert res.start_hour + 4 <= 10


def test_greedy_urgent_runs_now():
    res = GreedyScheduler().schedule_job(Job("u", 1000, 4, 48, "urgent"), CI)
    assert res.start_hour == 0 and res.carbon_saved_g == 0


def test_greedy_no_capacity_falls_back_to_run_now():
    res = GreedyScheduler(total_nodes=100).schedule_job(Job("big", 150, 4, 24), CI)
    assert np.isfinite(res.scheduled_carbon_g)
    assert res.start_hour == 0


def test_lp_never_worse_than_carbon_blind():
    jobs = [Job("A", 3000, 6, 24), Job("B", 2500, 4, 12), Job("C", 2000, 5, 36),
            Job("E", 800, 2, 6, "urgent")]
    lp = sum(r.scheduled_carbon_g for r in LPScheduler().schedule_batch(jobs, CI))
    blind = sum(r.scheduled_carbon_g for r in CarbonBlindScheduler().schedule_batch(jobs, CI))
    assert lp <= blind + 1e-6


def test_lp_infeasible_does_not_raise():
    jobs = [Job("u1", 80, 3, 10, "urgent"), Job("u2", 80, 3, 10, "urgent")]
    res = LPScheduler(total_nodes=100).schedule_batch(jobs, CI)
    assert [r.start_hour for r in res] == [0, 0]


def test_load_shift_only_defers_and_saves_with_perfect_forecast():
    ci = CI[:24]
    res = optimize_load_shift(np.full(24, 100.0), np.full(24, 1000.0), ci, ci, max_delay=12)
    assert res.carbon_saved_g > 0
    # energy can only move later, so the last hour's shiftable energy cannot move
    assert res.energy_shifted_kwh <= 100.0 * 23


def test_load_shift_infeasible_returns_baseline():
    ci = CI[:24]
    res = optimize_load_shift(np.full(24, 10.0), np.full(24, 6000.0), ci, ci)
    assert res.carbon_saved_g == 0 and res.optimized_carbon_g == res.baseline_carbon_g


@pytest.mark.parametrize("weight", [0.0, 0.5, 1.0])
def test_joint_schedule_within_deadline(weight):
    price = np.where(np.arange(48) % 24 < 6, 25.0, 75.0)
    out = joint_greedy_schedule(CI, price, Job("j", 1000, 4, 30), weight=weight)
    assert 0 <= out["start_hour"] <= 26
