import numpy as np

from src.models.simulator import PreemptiveScheduler, SimJob

CI = np.r_[np.linspace(400, 100, 24), np.linspace(100, 400, 24)]


def test_bumped_job_is_not_rescheduled_into_the_past():
    sim = PreemptiveScheduler(CI, total_nodes=100)
    flexible = SimJob("f", arrival=0, nodes=60, duration=4, deadline=40, priority="flexible")
    urgent = SimJob("u", arrival=23, nodes=80, duration=2, deadline=25, priority="urgent")
    sim.run([flexible, urgent])
    assert urgent.start == 23
    assert sim.preemptions == 1
    assert flexible.start is not None and flexible.start >= 23


def test_capacity_never_exceeded_when_feasible():
    sim = PreemptiveScheduler(CI, total_nodes=100)
    jobs = [SimJob(f"f{i}", 0, 30, 3, 48, "flexible") for i in range(5)]
    sim.run(jobs)
    assert sim.capacity.max() <= 100
