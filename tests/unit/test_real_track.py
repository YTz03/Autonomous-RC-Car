"""The rebuilt real track: picture, car model and its place in the app."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from autonomous_rc_car.core_pipeline.config import CarConfig, ControlConfig, SimConfig
from autonomous_rc_car.core_pipeline.contracts import DrivingCommand
from autonomous_rc_car.driving_controller import DrivingController
from autonomous_rc_car.driving_controller.vehicle import real_car
from autonomous_rc_car.fpv_simulator import FpvSimulator, RealTrackSimulator, make_simulator
from autonomous_rc_car.fpv_simulator.real_scene import FLOOR_PX, FLOOR_X0, FLOOR_X1, FLOOR_Z1, HALF_MAT_END_Z, _fold
from autonomous_rc_car.fpv_simulator.real_track import ROAD_W
from autonomous_rc_car.lane_perception import detector_for

CFG = SimConfig(track="real_mat", realism=False, max_duration_s=30.0)


def _drive(sim: RealTrackSimulator, wheel: float, speed: float, seconds: float) -> None:
    end = sim._elapsed + seconds
    while sim._elapsed < end:
        sim.send(DrivingCommand(wheel=wheel, speed=speed, state="DRIVING"))


def test_only_the_real_mat_uses_the_real_track_and_the_cars_detector() -> None:
    sim = make_simulator(CFG, CarConfig())
    assert isinstance(sim, RealTrackSimulator)
    assert type(detector_for(sim.detector_source)) is type(detector_for("car"))
    assert isinstance(make_simulator(SimConfig(track="oval")), FpvSimulator)


def test_the_cars_detector_finds_the_road_at_the_start() -> None:
    sim = RealTrackSimulator(replace(CFG, realism=True))
    det = detector_for("car")
    for _ in range(8):
        res = det.process(sim.read())
        sim.send(DrivingCommand(wheel=50.0, speed=0.0, state="DRIVING"))
    assert res.valid
    assert abs(res.offset_m) < 0.05


def test_same_seed_gives_the_same_run_and_another_seed_a_different_one() -> None:
    def picture(seed: int) -> np.ndarray:
        sim = RealTrackSimulator(SimConfig(track="real_mat", seed=seed))
        _drive(sim, 45.0, 20.0, 1.0)
        return sim.read().image

    assert np.array_equal(picture(1), picture(1))
    assert not np.array_equal(picture(1), picture(2))


def test_car_reacts_late_and_turns_less_to_the_left_than_to_the_right() -> None:
    sim = RealTrackSimulator(CFG, CarConfig(steer_half_range=127))  # enough to reach both stops
    _drive(sim, 50.0, 20.0, 0.1)
    assert sim.telemetry().distance_m == 0.0

    turned = []
    for wheel in (0.0, 100.0):
        sim.reset()
        _drive(sim, wheel, 18.0, 2.0)
        turned.append(sim._curvature)
    left, right = turned
    assert 0.11 < left < 0.13
    assert -0.33 < right < -0.26


def test_driving_straight_on_leaves_the_road_and_the_wall_stops_the_car() -> None:
    sim = RealTrackSimulator(CFG)
    _drive(sim, 50.0, 40.0, 12.0)
    tel = sim.telemetry()
    assert tel.lane_exits == 1
    assert tel.off_track_frames > 0
    assert sim.state().speed_mps == 0.0


def test_on_the_half_mat_the_road_ends_at_the_paper_and_the_car_counts_as_off() -> None:
    half = make_simulator(replace(CFG, track="real_mat_half"), CarConfig())
    whole = make_simulator(CFG, CarConfig())
    end = round((FLOOR_Z1 - HALF_MAT_END_Z) * FLOOR_PX)
    assert np.array_equal(half._scene.floor_map[:end], whole._scene.floor_map[:end])
    # the paper is one smooth grey, bare floor is speckled: compare a spot with no painted line
    row, col = end + round(0.5 * FLOOR_PX), round((-4.0 - FLOOR_X0) * FLOOR_PX)
    spot = np.s_[row : row + 100, col : col + 100]
    assert half._scene.floor_map[spot].std() > 2.0 * whole._scene.floor_map[spot].std()
    half._x, half._z = 0.0, HALF_MAT_END_Z - 1.0
    half._score()
    assert half.telemetry().lane_exits == 1


def test_the_other_way_round_starts_on_the_road_and_counts_progress_forwards() -> None:
    sim = make_simulator(replace(CFG, track="real_mat_reverse"), CarConfig())
    det = detector_for(sim.detector_source)
    for _ in range(8):
        res = det.process(sim.read())
        sim.send(DrivingCommand(wheel=50.0, speed=0.0, state="DRIVING"))
    assert res.valid
    _drive(sim, 50.0, 20.0, 1.5)
    assert sim._progress > 1.0
    assert sim.telemetry().lane_exits == 0


def test_ground_outside_the_map_is_taken_from_its_edge() -> None:
    x = np.array([FLOOR_X0 - 7.0, 0.0, FLOOR_X1 + 3.0])
    folded = _fold(x, FLOOR_X0, FLOOR_X1, 5.0)
    assert folded[1] == 0.0
    assert FLOOR_X0 <= folded[0] <= FLOOR_X0 + 5.0
    assert FLOOR_X1 - 5.0 <= folded[2] <= FLOOR_X1


def test_view_from_above_has_the_requested_size() -> None:
    sim = RealTrackSimulator(CFG)
    assert sim.render_topdown((640, 480)).shape == (480, 640, 3)


@pytest.mark.parametrize("seed", [0, 1])
def test_old_steering_range_cannot_make_the_first_corner(seed: int) -> None:
    """Live on 2026-12-22 every run left the road, or stopped, at the first left corner."""
    sim = RealTrackSimulator(SimConfig(track="real_mat", seed=seed, max_duration_s=9.0), CarConfig(steer_half_range=20))
    det, ctl = detector_for("car"), DrivingController(ControlConfig())
    while (frame := sim.read()) is not None:
        sim.send(ctl.update(det.process(frame), frame.timestamp_s))
    assert sim.telemetry().laps_completed == 0
    assert sim._progress < 0.4 * sim._length


@pytest.mark.parametrize("track", ["teacher", "teacher_reverse"])
def test_the_teachers_track_starts_on_the_road_and_counts_progress_forwards(track: str) -> None:
    sim = make_simulator(replace(CFG, track=track), CarConfig())
    assert isinstance(sim, RealTrackSimulator)
    det = detector_for(sim.detector_source)
    for _ in range(8):
        res = det.process(sim.read())
        sim.send(DrivingCommand(wheel=50.0, speed=0.0, state="DRIVING"))
    assert res.valid
    _drive(sim, 50.0, 20.0, 1.5)
    assert sim._progress > 1.0
    assert sim.telemetry().lane_exits == 0
    assert sim.render_topdown((640, 480)).shape == (480, 640, 3)


def test_the_car_is_off_the_road_as_soon_as_one_wheel_crosses_a_line() -> None:
    sim = make_simulator(CFG, CarConfig())
    sim._heading, sim._z = 0.0, 3.0
    middle = float(sim._centre[np.argmin(np.hypot(sim._centre[:, 0], sim._centre[:, 1] - 3.0)), 0])
    half_car = 0.5 * 2.5 / 6.5 * ROAD_W
    for aside, off in ((0.0, False), (0.5 * ROAD_W - half_car - 0.15, False), (0.5 * ROAD_W - half_car + 0.15, True)):
        for side in (-1.0, 1.0):
            sim._x = middle + side * aside
            assert (sim._inside() < 0.0) is off, (aside, side)


def test_the_painted_edges_are_the_limits_of_the_teachers_road() -> None:
    sim = make_simulator(replace(CFG, track="teacher"), CarConfig())
    outer, inner = sim._edges
    assert sim._point_inside(tuple(map(float, outer.max(axis=0) + 1.0))) < 0.0
    assert sim._point_inside(tuple(map(float, inner[0]))) == pytest.approx(0.0, abs=0.05)
    assert min(sim._point_inside(tuple(map(float, p))) for p in sim._centre) > 0.5


def test_full_left_can_be_set_to_the_circle_measured_in_manual() -> None:
    sim = RealTrackSimulator(replace(CFG, track="teacher"), CarConfig(steer_half_range=127), left_stop=0.165)
    _drive(sim, 0.0, 18.0, 2.0)
    assert 0.14 < sim._curvature < 0.17


@pytest.mark.parametrize("track", ["teacher", "teacher_reverse"])
def test_a_healthy_car_laps_the_teachers_track_both_ways(track: str) -> None:
    """The whole chain: camera pictures, lane detection and the planned line.

    Regression: in the hairpin the road was lost or read as a straight, and the car turned back.
    """
    car = CarConfig(steer_trim=0, steer_half_range=127)
    sim = RealTrackSimulator(replace(CFG, track=track, healthy_car=True, max_duration_s=40.0), car)
    det, ctl = detector_for("car"), DrivingController(ControlConfig(max_speed=70.0), real_car(car))
    inside = []
    while (frame := sim.read()) is not None and not sim.telemetry().laps_completed:
        sim.send(ctl.update(det.process(frame), frame.timestamp_s))
        inside.append(sim._inside())
    assert sim.telemetry().laps_completed == 1
    assert min(inside) > -0.35  # at most 1 cm over a line


def test_healthy_car_turns_the_same_to_both_sides() -> None:
    sim, turned = RealTrackSimulator(replace(CFG, healthy_car=True), CarConfig(steer_trim=0, steer_half_range=127)), []
    for wheel in (0.0, 100.0):
        sim.reset()
        _drive(sim, wheel, 18.0, 2.0)
        turned.append(sim._curvature)
    assert turned[0] == pytest.approx(-turned[1], rel=0.03)
