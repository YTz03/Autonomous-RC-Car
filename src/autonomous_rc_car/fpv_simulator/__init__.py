"""Simulator of the real tracks, seen through the car's camera."""

from autonomous_rc_car.core_pipeline.config import CarConfig, SimConfig
from autonomous_rc_car.fpv_simulator.room_track import ROOM_TRACKS, RoomTrackSimulator
from autonomous_rc_car.fpv_simulator.telemetry import RaceTelemetry, VehicleState


def make_simulator(sim: SimConfig, car: CarConfig | None = None, *, draw_ahead: bool = False) -> RoomTrackSimulator:
    """The simulator of ``sim.track``."""
    return RoomTrackSimulator(sim, car, draw_ahead=draw_ahead)


__all__ = [
    "ROOM_TRACKS",
    "RaceTelemetry",
    "RoomTrackSimulator",
    "VehicleState",
    "make_simulator",
]
