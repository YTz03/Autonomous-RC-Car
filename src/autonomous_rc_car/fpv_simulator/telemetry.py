"""What a simulator reports about the car and a run."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Any

from autonomous_rc_car.core_pipeline.contracts import DrivingCommand


@dataclass
class VehicleState:
    """Instantaneous kinematic bicycle state and command latency queue."""

    x: float
    y: float
    yaw: float
    speed_mps: float
    steer_rad: float
    cmd_queue: deque[DrivingCommand]


@dataclass(frozen=True)
class RaceTelemetry:
    """Objective per-run race performance summary."""

    track: str
    laps_completed: int
    lap_times_s: tuple[float, ...]
    lane_exits: int
    off_track_frames: int
    mean_abs_offset_m: float
    max_abs_offset_m: float
    distance_m: float
    elapsed_s: float
    passed_min_goal: bool
    successful_laps: int = 0  # under 60 s with no whole wheel past a solid line

    def to_dict(self) -> dict[str, Any]:
        return {
            "track": self.track,
            "laps_completed": self.laps_completed,
            "lap_times_s": [round(t, 3) for t in self.lap_times_s],
            "lane_exits": self.lane_exits,
            "off_track_frames": self.off_track_frames,
            "mean_abs_offset_m": round(self.mean_abs_offset_m, 4),
            "max_abs_offset_m": round(self.max_abs_offset_m, 4),
            "distance_m": round(self.distance_m, 3),
            "elapsed_s": round(self.elapsed_s, 3),
            "passed_min_goal": self.passed_min_goal,
            "successful_laps": self.successful_laps,
        }
