"""Shared contracts, data models, and neutral default stages for autonomous_rc_car."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

import numpy as np


@dataclass(frozen=True)
class Frame:
    """Single visual observation emitted by a FrameSource."""

    image: np.ndarray
    frame_index: int
    timestamp_s: float


@dataclass(frozen=True)
class LanePerceptionResult:
    """Output of a PerceptionStage for a single Frame."""

    valid: bool = False
    confidence: float = 0.0
    center_line_px: np.ndarray | None = None
    offset_m: float = 0.0
    heading_rad: float = 0.0
    curvature: float = 0.0
    path_m: np.ndarray | None = None  # road centre ahead: (right, forward) metres from the camera
    road_width_m: float | None = None  # solid line to solid line, in the metres of path_m
    speed_mps: float | None = None  # measured speed of the car, when known
    turn_rate_rad_s: float | None = None  # measured turning of the car, + = left, when known
    next_corner: int = 0  # side the road is expected to turn to: -1 left, 1 right, 0 unknown
    debug_info: dict[str, Any] | None = None


@dataclass(frozen=True)
class DrivingCommand:
    """Canonical actuator command in percentages (wheel=50 straight, no reverse)."""

    wheel: float = 50.0
    speed: float = 0.0
    state: str = "NEUTRAL"


NEUTRAL_STOP = DrivingCommand(wheel=50.0, speed=0.0, state="STOP")


def clamp_command(cmd: DrivingCommand) -> DrivingCommand:
    """Clamp wheel and speed to [0.0, 100.0]; non-finite values fall back to safe stop."""
    wheel = float(cmd.wheel)
    speed = float(cmd.speed)
    if not (math.isfinite(wheel) and math.isfinite(speed)):
        return DrivingCommand(wheel=50.0, speed=0.0, state="SAFE_STOP")
    return DrivingCommand(
        wheel=min(100.0, max(0.0, wheel)),
        speed=min(100.0, max(0.0, speed)),
        state=cmd.state,
    )


@dataclass(frozen=True)
class RunSummary:
    """Aggregate metrics returned when Pipeline.run() finishes."""

    source: str
    frames: int
    duration_s: float
    mean_fps: float
    source_fps: float
    fps_fallback_used: bool
    stopped_reason: str
    run_dir: str | None = None


@runtime_checkable
class FrameSource(Protocol):
    """Input contract for video files, simulators, and live cameras."""

    @property
    def name(self) -> str: ...

    @property
    def fps(self) -> float: ...

    @property
    def size(self) -> tuple[int, int]: ...

    def read(self) -> Frame | None: ...

    def close(self) -> None: ...


@runtime_checkable
class CommandSink(Protocol):
    """Output contract for null sinks, simulators, and physical car drivers."""

    def send(self, cmd: DrivingCommand) -> None: ...

    def stop(self) -> None:
        """Halt now. On the real car this is final: commands sent afterwards are ignored."""
        ...

    def close(self) -> None: ...


@runtime_checkable
class PerceptionStage(Protocol):
    """Pluggable lane-perception stage."""

    def process(self, frame: Frame) -> LanePerceptionResult: ...


@runtime_checkable
class ControlStage(Protocol):
    """Pluggable steering and speed control stage."""

    def update(self, perception: LanePerceptionResult, timestamp_s: float) -> DrivingCommand: ...


@runtime_checkable
class OverlayStage(Protocol):
    """Pluggable overlay rendering stage."""

    def render(
        self,
        frame: Frame,
        perception: LanePerceptionResult,
        cmd: DrivingCommand,
    ) -> np.ndarray: ...


class NullCommandSink:
    """In-memory CommandSink that records sent commands for offline runs and tests."""

    def __init__(self) -> None:
        self.last_command: DrivingCommand | None = None
        self.history: list[DrivingCommand] = []
        self.stopped: bool = False
        self.closed: bool = False

    def send(self, cmd: DrivingCommand) -> None:
        self.last_command = cmd
        self.history.append(cmd)

    def stop(self) -> None:
        self.stopped = True
        self.send(NEUTRAL_STOP)

    def close(self) -> None:
        self.closed = True


class PassThroughPerception:
    """Default perception stage emitting an invalid/empty lane estimate."""

    def process(self, frame: Frame) -> LanePerceptionResult:
        return LanePerceptionResult(valid=False, confidence=0.0)


class NeutralController:
    """Default control stage emitting neutral steering and zero speed."""

    def update(self, perception: LanePerceptionResult, timestamp_s: float) -> DrivingCommand:
        return DrivingCommand(wheel=50.0, speed=0.0, state="NEUTRAL")


class PassThroughOverlay:
    """Default overlay stage returning an unmodified copy of the source frame."""

    def render(
        self,
        frame: Frame,
        perception: LanePerceptionResult,
        cmd: DrivingCommand,
    ) -> np.ndarray:
        return frame.image.copy()
