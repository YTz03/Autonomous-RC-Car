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


def _beside_the_road(sim: RoomTrackSimulator, over_edge_cm: float) -> None:
    """Put the car along the road with the outer side of its right or left wheels past an edge."""
    outer = sim._edges[0]
    i = int(np.argmin(np.hypot(*(outer - (sim._x, sim._z)).T)))  # the straight by the start
    t = outer[(i + 4) % len(outer)] - outer[i - 4]
    sim._heading = math.atan2(-t[0], t[1])
    out = outer[i] - sim._centre[int(np.argmin(np.hypot(*(sim._centre - outer[i]).T)))]
    out = out / np.hypot(*out)
    middle = outer[i] + out * (over_edge_cm - 1.25)
    sim._x, sim._z = middle + 1.4 * np.array([math.sin(sim._heading), -math.cos(sim._heading)])


@pytest.mark.parametrize(
    ("over_edge_cm", "exit_"),
    [(0.4, False), (0.8, False), (1.3, True), (2.5, True)],  # line 0.5 cm, wheel 0.5 cm
)
def test_an_exit_is_a_whole_wheel_past_the_line(over_edge_cm: float, exit_: bool) -> None:
    sim = make_simulator(CFG, CarConfig())
    _beside_the_road(sim, over_edge_cm)
    assert (sim._past_line() > 0.0) == exit_
    sim._score()
    assert sim.telemetry().lane_exits == int(exit_)


@pytest.mark.parametrize(("seconds", "left_road", "good"), [(30.0, False, 1), (61.0, False, 0), (30.0, True, 0)])
def test_a_lap_is_successful_under_a_minute_without_an_exit(seconds: float, left_road: bool, good: int) -> None:
    sim = make_simulator(CFG, CarConfig())
    if left_road:
        start = sim._x, sim._z, sim._heading
        _beside_the_road(sim, 2.5)
        sim._score()
        sim._x, sim._z, sim._heading = start
        sim._score()
    sim._elapsed, sim._progress = seconds, sim._length + 1.0
    sim._score()
    tel = sim.telemetry()
    assert (tel.laps_completed, tel.successful_laps, tel.passed_min_goal) == (1, good, bool(good))


def test_drawing_ahead_gives_the_same_drive() -> None:
    def drive(draw_ahead: bool):
        sim = make_simulator(replace(CFG, realism=True, seed=5), CarConfig(), draw_ahead=draw_ahead)
        pictures = []
        for i in range(30):
            pictures.append(sim.read())
            sim.send(DrivingCommand(wheel=30.0 + i, speed=25.0, state="DRIVING"))
        sim.close()
        return pictures

    for plain, ahead in zip(drive(False), drive(True), strict=True):
        assert plain.timestamp_s == ahead.timestamp_s
        assert np.array_equal(plain.image, ahead.image)


@pytest.mark.parametrize("draw_ahead", [False, True])
def test_late_pictures_pass_in_the_cars_time_without_being_drawn(draw_ahead: bool) -> None:
    sim = make_simulator(CFG, CarConfig(), draw_ahead=draw_ahead)

    def next_picture():
        frame = sim.read()
        sim.send(DrivingCommand(wheel=50.0, speed=25.0, state="DRIVING"))
        return frame

    first = next_picture()
    sim.keep_up(1.0)  # the computer stalled for a second
    frames = [next_picture(), next_picture()]
    late = frames[-1]
    assert first.frame_index == 0
    assert late.timestamp_s >= 0.9
    assert late.frame_index == pytest.approx(late.timestamp_s * sim.fps, abs=1)
    assert sim.skipped >= 20
    sim.close()
