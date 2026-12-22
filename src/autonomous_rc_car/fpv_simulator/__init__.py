"""Realistic FPV car & closed-loop track simulator (Gate 2b)."""

from autonomous_rc_car.core_pipeline.config import CarConfig, SimConfig
from autonomous_rc_car.fpv_simulator.real_track import RealTrackSimulator
from autonomous_rc_car.fpv_simulator.simulator import (
    FpvSimulator,
    RaceTelemetry,
    VehicleState,
)
from autonomous_rc_car.fpv_simulator.tracks import TrackLayout, build_track


def make_simulator(sim: SimConfig, car: CarConfig | None = None) -> FpvSimulator | RealTrackSimulator:
    """The rebuilt real track for ``real_mat*`` and ``teacher*``, a generated track for every other name."""
    return RealTrackSimulator(sim, car) if sim.track.startswith(("real_mat", "teacher")) else FpvSimulator(sim)


__all__ = [
    "FpvSimulator",
    "RaceTelemetry",
    "RealTrackSimulator",
    "TrackLayout",
    "VehicleState",
    "build_track",
    "make_simulator",
]
