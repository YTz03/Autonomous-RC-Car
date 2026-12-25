"""A whole simulated lap, seen and driven as the real car is: its detector and controller."""

from __future__ import annotations

import threading
from dataclasses import replace

import pytest

from autonomous_rc_car.core_pipeline.config import load_config
from autonomous_rc_car.core_pipeline.pipeline import Pipeline
from autonomous_rc_car.driving_controller import DrivingController, real_car
from autonomous_rc_car.fpv_simulator import make_simulator
from autonomous_rc_car.lane_perception import RoadDetector

PINK = pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="the simulated car swings wide in the pink board's right-hand U-turn and leaves the board"
)


@pytest.mark.parametrize("track", ["white", "white_reverse", pytest.param("pink", marks=PINK), "pink_reverse"])
def test_the_car_drives_a_whole_lap(track: str) -> None:
    cfg = load_config("config/default.yaml", cli_overrides={"source": "sim"}, sim_overrides={"track": track})
    sim = make_simulator(replace(cfg.sim, max_duration_s=45.0), cfg.car)
    lapped = threading.Event()

    def stop_after_a_lap(*_seen) -> None:
        if sim.telemetry().laps_completed:
            lapped.set()

    Pipeline(
        source=sim,
        sink=sim,
        perception=RoadDetector(cfg.perception),
        control=DrivingController(cfg.control, real_car(cfg.car)),
        frame_callback=stop_after_a_lap,
    ).run(stop_event=lapped)

    end = sim.telemetry()
    print(f"{track}: laps={end.laps_completed} lap_times={end.lap_times_s} exits={end.lane_exits} at {end.elapsed_s:.1f}s")
    assert end.laps_completed >= 1
    assert end.lane_exits <= 1
