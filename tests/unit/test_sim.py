"""Unit tests for TrackLayout, FpvSimulator physics, telemetry, and 002 perception transfer."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from autonomous_rc_car.core_pipeline.config import PerceptionConfig, SimConfig
from autonomous_rc_car.core_pipeline.contracts import NEUTRAL_STOP, DrivingCommand
from autonomous_rc_car.fpv_simulator.simulator import FpvSimulator
from autonomous_rc_car.fpv_simulator.tracks import build_track
from autonomous_rc_car.lane_perception.detector import LaneDetector


@pytest.mark.parametrize("track_name", ["oval", "s_curve", "hairpin"])
@pytest.mark.parametrize("style", ["dark_on_light", "light_on_dark"])
def test_tracks_and_perception_transfer_across_polarities(track_name: str, style: str) -> None:
    for realism in (True, False):
        cfg = SimConfig(track=track_name, style=style, realism=realism, max_duration_s=1.2)
        sim = FpvSimulator(cfg)
        det = LaneDetector(PerceptionConfig())

        valid_cnt = 0
        total = 0
        for _ in range(15):
            fr = sim.read()
            assert fr is not None
            res = det.process(fr)
            total += 1
            if res.valid and res.confidence >= 0.4:
                valid_cnt += 1
            sim.send(DrivingCommand(wheel=50.0, speed=40.0, state="DRIVING"))
        sim.close()
        assert valid_cnt / total >= 0.95


def test_custom_mat_image_loading(tmp_path: Path) -> None:
    # Build a synthetic top-down mat and save as PNG
    base = build_track("oval", style="dark_on_light")
    mat_path = tmp_path / "custom_mat.png"
    cv2.imwrite(str(mat_path), base.map_canvas)

    loaded = build_track(
        "oval",
        style="dark_on_light",
        custom_mat_path=str(mat_path),
        custom_mat_width_m=base.map_canvas.shape[1] / base.px_per_m,
    )
    assert loaded.map_canvas.shape == base.map_canvas.shape

    sim = FpvSimulator(
        SimConfig(
            track="oval",
            custom_mat_path=str(mat_path),
            custom_mat_width_m=base.map_canvas.shape[1] / base.px_per_m,
        )
    )
    fr = sim.read()
    assert fr is not None
    res = LaneDetector().process(fr)
    assert res.valid is True
    sim.close()


def test_vehicle_physics_lag_latency_and_stop() -> None:
    # Speed = 0% stays stationary
    sim = FpvSimulator(SimConfig(latency_s=0.08, fps=25.0, steer_lag_s=0.06, speed_lag_s=0.10, realism=False))
    x0, y0, yaw0 = sim.state().x, sim.state().y, sim.state().yaw
    for _ in range(10):
        sim.read()
        sim.send(NEUTRAL_STOP)
    assert math.isclose(sim.state().x, x0, abs_tol=1e-9)
    assert math.isclose(sim.state().y, y0, abs_tol=1e-9)
    assert math.isclose(sim.state().yaw, yaw0, abs_tol=1e-9)

    # Straight forward drives straight
    sim.reset()
    yaw_s = sim.state().yaw
    for _ in range(15):
        sim.read()
        sim.send(DrivingCommand(wheel=50.0, speed=60.0, state="DRIVING"))
    assert sim.telemetry().distance_m > 0.10
    assert abs(sim.state().yaw - yaw_s) < 1e-3

    # Latency delay: first 2 steps (0.08s @ 25fps = 2 steps) receive queued neutral stop before turning left
    sim.reset()
    yaw_before = sim.state().yaw
    sim.read()
    sim.send(DrivingCommand(wheel=10.0, speed=70.0, state="DRIVING"))
    assert sim.state().speed_mps == 0.0
    sim.read()
    sim.send(DrivingCommand(wheel=10.0, speed=70.0, state="DRIVING"))
    assert sim.state().speed_mps == 0.0
    # Step 3 pops first left command; speed & left yaw smoothly ramp up (lag)
    sim.read()
    sim.send(DrivingCommand(wheel=10.0, speed=70.0, state="DRIVING"))
    v1 = sim.state().speed_mps
    assert 0.0 < v1 < 0.85 * 0.70
    for _ in range(10):
        sim.read()
        sim.send(DrivingCommand(wheel=10.0, speed=70.0, state="DRIVING"))
    assert sim.state().yaw > yaw_before + 0.1

    # Right turn decreases yaw
    sim.reset()
    yaw_r0 = sim.state().yaw
    for _ in range(15):
        sim.read()
        sim.send(DrivingCommand(wheel=90.0, speed=70.0, state="DRIVING"))
    assert sim.state().yaw < yaw_r0 - 0.1

    # stop() halts throttle immediately
    sim.stop()
    assert sim.state().speed_mps == 0.0
    sim.close()


import math


def test_telemetry_laps_exits_and_deterministic_seeds() -> None:
    # Deliberate off-track turn counts lane_exits >= 1 and off_track_frames > 0
    sim_off = FpvSimulator(SimConfig(track="oval", max_duration_s=5.0, realism=False))
    for _ in range(60):
        fr = sim_off.read()
        if fr is None:
            break
        sim_off.send(DrivingCommand(wheel=100.0, speed=80.0, state="DRIVING"))
    tel_off = sim_off.telemetry()
    assert tel_off.lane_exits >= 1
    assert tel_off.off_track_frames > 0
    assert tel_off.max_abs_offset_m > 0.15

    # Controlled loop around oval completes >= 1 lap
    sim_lap = FpvSimulator(SimConfig(track="oval", max_duration_s=20.0, realism=False))
    while True:
        fr = sim_lap.read()
        if fr is None:
            break
        _, off_m, tang = sim_lap.track.project_pose(sim_lap.state().x, sim_lap.state().y)
        psi_err = ((tang - sim_lap.state().yaw + math.pi) % (2.0 * math.pi)) - math.pi
        wheel = float(np.clip(50.0 - 45.0 * (2.5 * off_m + 1.0 * psi_err), 0.0, 100.0))
        sim_lap.send(DrivingCommand(wheel=wheel, speed=70.0, state="DRIVING"))
        if sim_lap.telemetry().laps_completed >= 1:
            break
    assert sim_lap.telemetry().laps_completed >= 1
    assert len(sim_lap.telemetry().lap_times_s) >= 1
    assert sim_lap.telemetry().lap_times_s[0] > 2.0

    # Deterministic seeded runs produce identical frames & telemetry
    cfg_det = SimConfig(track="s_curve", realism=True, seed=123, max_duration_s=1.0)
    s1 = FpvSimulator(cfg_det)
    s2 = FpvSimulator(cfg_det)
    for _ in range(15):
        f1 = s1.read()
        f2 = s2.read()
        assert f1 is not None and f2 is not None
        assert np.array_equal(f1.image, f2.image)
        cmd = DrivingCommand(wheel=42.0, speed=55.0, state="DRIVING")
        s1.send(cmd)
        s2.send(cmd)
    assert s1.telemetry().to_dict() == s2.telemetry().to_dict()
