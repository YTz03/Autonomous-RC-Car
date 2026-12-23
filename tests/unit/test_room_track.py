"""The boards in their room: picture, car and the app's choice of simulator."""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pytest

from autonomous_rc_car.core_pipeline.config import CarConfig, SimConfig
from autonomous_rc_car.core_pipeline.contracts import DrivingCommand
from autonomous_rc_car.fpv_simulator import RoomTrackSimulator, make_simulator
from autonomous_rc_car.lane_perception import detector_for

CFG = SimConfig(track="white", realism=False, max_duration_s=15.0)


@pytest.mark.parametrize("track", ["white", "white_reverse", "pink", "pink_reverse"])
def test_the_car_starts_on_the_road_and_the_detector_finds_it(track: str) -> None:
    # each board with the camera it was recorded with: the regular car's on white, Jonathan's on pink
    sim = make_simulator(replace(CFG, track=track, healthy_car=track.startswith("white")), CarConfig())
    assert isinstance(sim, RoomTrackSimulator)
    assert sim._inside() > 0.0
    det = detector_for(sim.detector_source)
    for _ in range(8):
        res = det.process(sim.read())
        sim.send(DrivingCommand(wheel=50.0, speed=0.0, state="DRIVING"))
    assert res.valid
    assert abs(res.offset_m) < 0.08


def test_same_seed_gives_the_same_run() -> None:
    def picture(seed: int) -> np.ndarray:
        sim = make_simulator(replace(CFG, realism=True, seed=seed), CarConfig())
        for _ in range(20):
            sim.send(DrivingCommand(wheel=45.0, speed=20.0, state="DRIVING"))
        return sim.read().image

    assert np.array_equal(picture(1), picture(1))
    assert not np.array_equal(picture(1), picture(2))


def test_the_seed_tilts_only_the_regular_cars_camera() -> None:
    def tilt(seed: int, **changes: object) -> float:
        return make_simulator(replace(CFG, realism=True, seed=seed, **changes), CarConfig())._tilt

    tilts = [tilt(seed) for seed in range(20)]
    assert min(tilts) < -0.01 < 0.01 < max(tilts)
    assert max(map(abs, tilts)) <= math.radians(1.5)
    assert tilt(3, camera_tilt_spread_deg=0.0) == 0.0
    assert tilt(3, healthy_car=False) == 0.0


def test_only_jonathans_car_takes_the_trim() -> None:
    def turned(healthy: bool, trim: int, wheel: float = 50.0) -> float:
        car = CarConfig(steer_half_range=127, steer_trim=trim)
        sim = make_simulator(replace(CFG, healthy_car=healthy), car)
        for _ in range(40):
            sim.send(DrivingCommand(wheel=wheel, speed=20.0, state="DRIVING"))
        return sim._curvature

    assert turned(True, -21) == turned(True, 0)
    assert abs(turned(True, 0)) < 0.01  # nearly straight
    assert turned(False, -21) != turned(False, 0)
    assert abs(turned(False, -21)) < 0.01
    assert turned(True, 0, wheel=20.0) > 0.06  # left of the car is positive
    assert turned(True, 0, wheel=80.0) < -0.05


def _along_the_centre(sim: RoomTrackSimulator, look_cm: float = 6.0) -> float:
    """Wheel that steers for the road's centre a little way ahead, knowing where the car is."""
    centre, (x, z), heading = sim._centre, sim._camera(), sim._heading
    j, gone = int(np.argmin(np.hypot(*(centre - (x, z)).T))), 0.0
    while gone < look_cm:
        k = (j + sim._along) % len(centre)
        gone, j = gone + float(np.hypot(*(centre[k] - centre[j]))), k
    dx, dz = centre[j] - (sim._x, sim._z)
    ahead = -math.sin(heading) * dx + math.cos(heading) * dz
    left = -(math.cos(heading) * dx + math.sin(heading) * dz)
    return float(np.clip(50.0 - 1200.0 * left / (ahead**2 + left**2), 0.0, 100.0))


@pytest.mark.parametrize("track", ["white", "white_reverse", "pink", "pink_reverse"])
def test_the_road_can_be_lapped(track: str) -> None:
    cfg = replace(CFG, track=track, max_duration_s=60.0, width=160, height=90)
    sim = make_simulator(cfg, CarConfig(steer_half_range=127))
    while sim.read() is not None and not sim.telemetry().laps_completed:
        sim.send(DrivingCommand(wheel=_along_the_centre(sim), speed=22.0, state="DRIVING"))
    assert sim.telemetry().laps_completed == 1
    # this simple driver follows the middle; the pink board's wide hairpins ask for a better line
    assert sim.telemetry().lane_exits <= (0 if track.startswith("white") else 3)
