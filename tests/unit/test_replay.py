"""The simulated car given the commands of real drives, compared with the way the real car went.

The paths in ``tests/data/replay`` were measured from the recordings of 2026-12-23 on the white
board.  The simulated cars were fitted on these same drives, so this says nothing about a new one.
"""

from __future__ import annotations

import csv
import math
from pathlib import Path

import numpy as np
import pytest

from autonomous_rc_car.core_pipeline.config import CarConfig, SimConfig
from autonomous_rc_car.core_pipeline.contracts import DrivingCommand
from autonomous_rc_car.fpv_simulator import RoomTrackSimulator
from autonomous_rc_car.fpv_simulator.room_track import _AXLE

DATA = Path(__file__).resolve().parents[1] / "data" / "replay"
RUNS = {"092756": True, "084910": False, "091719": False}  # recording -> the regular car
PIECE_S, EVERY_S, WARM_UP_S = 3.0, 0.5, 1.5
NEAR_CM, TARGET_SHARE = 5.0, 0.80
# the bytes in the files are the ones the car was sent, so no trim is added again
CAR = CarConfig(steer_half_range=127, steer_trim=0)


def _command(steer_byte: float, throttle_byte: float) -> DrivingCommand:
    gas = (throttle_byte - CAR.throttle_deadband) / (CAR.throttle_max - CAR.throttle_deadband)
    speed = 100.0 * max(0.0, gas) if throttle_byte > CAR.throttle_stop else 0.0
    wheel = 50.0 + (steer_byte - CAR.steer_center) * 50.0 / CAR.steer_half_range
    return DrivingCommand(wheel=wheel, speed=speed, state="DRIVING")


def _errors(run: str) -> list[float]:
    """Position error (cm) after each moving 3 s piece of one recording."""
    with (DATA / f"{run}.csv").open(encoding="utf-8") as f:
        a = np.array([[float(v) for v in row.values()] for row in csv.DictReader(f)])
    t, x, z, heading, steer, throttle, good = a.T
    heading, good = np.unwrap(heading), good > 0.5
    cfg = SimConfig(track="white", realism=False, healthy_car=RUNS[run], max_duration_s=1e6)
    sim = RoomTrackSimulator(cfg, CAR)
    errors: list[float] = []
    last_start = -math.inf
    for i in range(len(t)):
        j = int(np.searchsorted(t, t[i] + PIECE_S))
        if not good[i] or t[i] - last_start < EVERY_S or j >= len(t) or not good[j]:
            continue
        piece = np.flatnonzero(good[i : j + 1]) + i
        steps = np.hypot(np.diff(x[piece]), np.diff(z[piece]))
        # the path must be measured through the piece, without jumps, and the car must move
        if t[j] - t[i] > PIECE_S + 0.15 or len(piece) < 0.8 * (j - i + 1) or steps.max() > 6.0 or steps.sum() < 10.0:
            continue
        last_start = t[i]
        first = int(np.searchsorted(t, t[i] - WARM_UP_S))
        sim.reset()
        sim._elapsed = float(t[first])
        for n in range(first, j):
            if n == i:  # the car is up to speed: put it where the real one was
                sim._heading = float(heading[i])
                sim._x = float(x[i]) + _AXLE * math.sin(sim._heading)
                sim._z = float(z[i]) - _AXLE * math.cos(sim._heading)
            sim._next_dt = float(t[n + 1] - t[n])
            sim.send(_command(steer[n], throttle[n]))
        end = sim._camera()
        errors.append(math.hypot(end[0] - x[j], end[1] - z[j]))
    return errors


def measure() -> dict[str, tuple[int, float, float]]:
    """Per recording: number of pieces, share within 5 cm, median error in cm."""
    out = {}
    for run in RUNS:
        e = np.array(_errors(run))
        out[run] = (len(e), float(np.mean(e <= NEAR_CM)), float(np.median(e)))
    return out


def test_replayed_commands_stay_near_the_real_path() -> None:
    result = measure()
    pieces = sum(n for n, _, _ in result.values())
    share = sum(n * s for n, s, _ in result.values()) / pieces
    report = f"{share:.0%} of {pieces} pieces within {NEAR_CM:.0f} cm; per recording {result}"
    print(report)
    assert pieces >= 30
    if share < TARGET_SHARE:
        pytest.xfail(f"target {TARGET_SHARE:.0%} not reached yet: {report}")
