"""Realistic FPV car & closed-loop track simulator (Gate 2b)."""

from autonomous_rc_car.fpv_simulator.simulator import (
    FpvSimulator,
    RaceTelemetry,
    VehicleState,
)
from autonomous_rc_car.fpv_simulator.backgrounds import floor_texture, wall_backdrop
from autonomous_rc_car.fpv_simulator.tracks import TrackLayout, build_track

__all__ = [
    "FpvSimulator",
    "RaceTelemetry",
    "TrackLayout",
    "VehicleState",
    "build_track",
]
