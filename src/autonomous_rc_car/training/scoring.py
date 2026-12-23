"""Fitness scoring for simulated driving rollouts."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from autonomous_rc_car.fpv_simulator.telemetry import RaceTelemetry


@dataclass(frozen=True)
class ScoreWeights:
    """Weights converting RaceTelemetry metrics into a scalar fitness score."""

    distance_weight: float = 10.0
    lap_bonus: float = 100.0
    time_penalty_per_s: float = 1.5
    lane_exit_penalty: float = 150.0
    off_track_frame_penalty: float = 5.0
    mean_offset_penalty: float = 10.0


def score_telemetry(
    telemetry: RaceTelemetry,
    weights: ScoreWeights | None = None,
) -> float:
    """Compute scalar fitness score from a single RaceTelemetry snapshot."""
    w = weights or ScoreWeights()
    return float(
        w.distance_weight * telemetry.distance_m
        + w.lap_bonus * telemetry.laps_completed
        - w.time_penalty_per_s * telemetry.elapsed_s
        - w.lane_exit_penalty * telemetry.lane_exits
        - w.off_track_frame_penalty * telemetry.off_track_frames
        - w.mean_offset_penalty * telemetry.mean_abs_offset_m
    )


def score_rollouts(
    telemetries: Sequence[RaceTelemetry],
    weights: ScoreWeights | None = None,
) -> float:
    """Compute mean fitness score across one or more track rollouts."""
    if not telemetries:
        raise ValueError("telemetries must contain at least one RaceTelemetry")
    return sum(score_telemetry(t, weights) for t in telemetries) / float(len(telemetries))
