"""RoadDetector: locks on straights and 90 degree corners and ignores a speckled floor."""

from __future__ import annotations

import math

import cv2
import numpy as np
import pytest

from autonomous_rc_car.core_pipeline.config import SimConfig
from autonomous_rc_car.core_pipeline.contracts import Frame
from autonomous_rc_car.driving_controller.controller import DrivingController
from autonomous_rc_car.fpv_simulator.simulator import FpvSimulator
from autonomous_rc_car.lane_perception import RoadDetector, detector_for
from autonomous_rc_car.lane_perception import floor_plane as fp


def _road_frame(side: int, pose: tuple[float, float, float], floor: fp.Floor = fp.MAT) -> np.ndarray:
    """The road on bright paper as the car camera sees it (camera heights, radians)."""
    return _paint(floor, [fp.place(floor.road_line(side, o * floor.road_w, 8.0, 8.0), pose) for o in (-0.5, 0.0, 0.5)])


def _paint(floor: fp.Floor, lines: list[np.ndarray]) -> np.ndarray:
    """Left edge, dashed centre and right edge, given as points on the floor."""
    img = np.full((360, 640, 3), 200, np.uint8)
    for offset, pts in zip((-0.5, 0.0, 0.5), lines):
        for i in range(len(pts) - 1):
            if offset == 0.0 and i % 5 > 2:
                continue  # dashed
            (x0, z0), (x1, z1) = pts[i], pts[i + 1]
            if min(z0, z1) < 1.2 or max(abs(x0) / z0, abs(x1) / z1) > 1.4:
                continue
            u, v = floor.to_pixels(np.array([x0, x1]), np.array([z0, z1]))
            width = max(1, int(24 / z0))
            cv2.line(img, (int(2 * u[0]), int(2 * v[0])), (int(2 * u[1]), int(2 * v[1])), (30,) * 3, width)
    return img


def _speckled_floor(rng: np.random.Generator) -> np.ndarray:
    img = np.full((360, 640, 3), 180, np.uint8)
    for _ in range(350):
        centre = (int(rng.integers(0, 640)), int(rng.integers(190, 360)))
        axes = (int(rng.integers(2, 14)), int(rng.integers(2, 8)))
        cv2.ellipse(img, centre, axes, float(rng.integers(0, 180)), 0, 360, (40, 40, 40), -1)
    return img


def _run(det: RoadDetector, img: np.ndarray, frames: int = 4, start: int = 0):
    return [det.process(Frame(img, i, i / 25)) for i in range(start, start + frames)][-1]


def test_locks_on_straight_with_correct_side() -> None:
    centred = _run(RoadDetector(), _road_frame(fp.STRAIGHT, (0.0, 3.0, 0.0)))
    assert centred.valid and abs(centred.offset_m) < 0.02 and abs(centred.heading_rad) < 0.1

    right = _run(RoadDetector(), _road_frame(fp.STRAIGHT, (0.5, 3.0, 0.0)))
    assert right.valid and right.offset_m < -0.04  # road to the right -> negative offset

    left = _run(RoadDetector(), _road_frame(fp.STRAIGHT, (-0.5, 3.0, 0.0)))
    assert left.valid and left.offset_m > 0.04


def test_recognises_90_degree_corner_on_both_sides() -> None:
    for side, name in ((fp.LEFT, "left corner"), (fp.RIGHT, "right corner")):
        res = _run(RoadDetector(), _road_frame(side, (0.1, 3.2, 0.05 * side)), 5)
        assert res.valid and res.debug_info["shape"] == name
        start, end = res.path_m[0], res.path_m[-1]
        assert math.copysign(1, end[0] - start[0]) == side  # the path bends to that side
        assert abs(end[0]) > 0.5
        for key in ("left_line_px", "right_line_px"):
            assert len(res.debug_info[key]) >= 2


@pytest.mark.parametrize("floor", fp.FLOORS)
def test_finds_out_which_road_it_is_on(floor: fp.Floor) -> None:
    det = RoadDetector()
    res = _run(det, _road_frame(fp.STRAIGHT, (0.3, 3.0, 0.05), floor), 12)
    assert res.valid and det.floor is floor
    centre = -res.offset_m * fp.MAT.road_w / det.cfg.lane_width_m  # camera heights to the right
    assert abs(centre - (0.3 + 0.5 * 0.05)) < 0.15


def test_follows_the_s_bend_of_the_course() -> None:
    det, floor = RoadDetector(), fp.COURSE
    s = np.arange(0.0, 34.0, 0.125)
    # straight, bend to the right, bend back to the left, straight
    turn = np.where((s > 12) & (s < 16), 1 / 3.5, 0.0) - np.where((s > 16) & (s < 20), 1 / 3.5, 0.0)
    h = np.cumsum(turn) * 0.125
    road = np.column_stack([np.cumsum(np.sin(h)), np.cumsum(np.cos(h))]) * 0.125
    lines = [fp.beside(road, o * floor.road_w) for o in (-0.5, 0.0, 0.5)]
    off = []
    for i, k in enumerate(range(16, 190)):  # drive along the centre, one sample per frame
        c, sn = math.cos(h[k]), math.sin(h[k])
        seen = [(p - road[k]) @ np.array([[c, sn], [-sn, c]]) for p in lines]
        res = det.process(Frame(_paint(floor, seen), i, i / 25))
        if i > 12:
            assert res.valid and det.floor is floor
            path = res.path_m * fp.MAT.road_w / det.cfg.lane_width_m
            target = seen[1][np.argmin(np.abs(np.hypot(*seen[1].T) - 2.5) + 9.0 * (seen[1][:, 1] < 0))]
            off.append(np.hypot(*(path - target).T).min())
    assert np.mean(off) < 0.25 and np.max(off) < 0.8


def test_plain_straight_is_not_taken_for_a_corner() -> None:
    res = _run(RoadDetector(), _road_frame(fp.STRAIGHT, (0.1, 3.0, 0.03)), 8)
    assert res.valid and res.debug_info["shape"] == "straight"


def test_next_corner_is_expected_on_the_side_of_the_blank_mat() -> None:
    rng = np.random.default_rng(5)
    floor = _speckled_floor(rng)
    road = _road_frame(fp.STRAIGHT, (0.0, 3.0, 0.0))
    # everything right of the right edge line is floor
    v = np.arange(200, 360)
    z = np.linspace(1.2, 30.0, 4000)
    u_edge, v_edge = fp.MAT.to_pixels(np.full_like(z, 0.6 * fp.MAT.road_w), z)
    for row in v:
        edge = max(0, int(2 * u_edge[int(np.argmin(np.abs(2 * v_edge - row)))]))
        road[row, edge:] = floor[row, edge:]
    assert _run(RoadDetector(), road, 12).next_corner == fp.LEFT
    assert _run(RoadDetector(), road[:, ::-1].copy(), 12).next_corner == fp.RIGHT


def test_speckled_floor_is_not_a_road() -> None:
    rng = np.random.default_rng(3)
    for _ in range(10):
        assert not _run(RoadDetector(), _speckled_floor(rng), 6).valid


def test_lost_road_is_remembered_for_a_while_then_reported_lost() -> None:
    det = RoadDetector()
    assert _run(det, _road_frame(fp.LEFT, (0.0, 2.0, 0.0)), 5).valid
    blank = np.full((360, 640, 3), 200, np.uint8)
    assert _run(det, blank, 3, 5).debug_info["state"] == "MEMORY"
    assert not _run(det, blank, 110, 8).valid


def test_floor_odometry_measures_forward_motion() -> None:
    rng = np.random.default_rng(1)
    points = np.column_stack([rng.uniform(-4, 4, 400), rng.uniform(1.5, 9, 400)])

    def view(forward: float) -> np.ndarray:
        img = np.full((360, 640, 3), 180, np.uint8)
        z = points[:, 1] - forward
        for u, v, d in zip(*fp.MAT.to_pixels(points[:, 0], z), z):
            if d > 1.2:
                cv2.circle(img, (int(32 * u), int(32 * v)), int(16 * 14 / d), (50, 50, 50), -1, cv2.LINE_AA, 4)
        return img

    odometry = fp.FloorOdometry(fp.MAT)
    assert odometry.update(view(0.0)) is None
    side, forward, turn = odometry.update(view(0.1))
    assert abs(forward - 0.1) < 0.02 and abs(side) < 0.02 and abs(turn) < 0.02


def test_every_usual_source_uses_the_road_detector() -> None:
    for source in ("car", "video", "sim"):
        assert isinstance(detector_for(source, None, SimConfig()), RoadDetector)
    assert not isinstance(detector_for("sim", None, SimConfig(style="light_on_dark")), RoadDetector)


@pytest.mark.parametrize("track", ["oval", "s_curve", "hairpin", "tight_circuit"])
def test_drives_a_lap_of_the_generated_tracks(track: str) -> None:
    sim = FpvSimulator(SimConfig(track=track, max_duration_s=32.0))
    det, ctrl = detector_for("sim", None, sim.cfg), DrivingController()
    lost = 0
    while (frame := sim.read()) is not None and sim.telemetry().laps_completed == 0:
        seen = det.process(frame)
        lost += not seen.valid
        sim.send(ctrl.update(seen, frame.timestamp_s))
    assert sim.telemetry().laps_completed == 1
    assert sim.telemetry().off_track_frames == 0
    assert lost < 20  # only before the first lock
