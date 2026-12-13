"""Core pipeline, contracts, configuration, and run recorder for autonomous_rc_car."""

from autonomous_rc_car.config import (
    ConfigError,
    ControlConfig,
    PerceptionConfig,
    PipelineConfig,
    RunConfig,
    load_config,
)
from autonomous_rc_car.contracts import (
    NEUTRAL_STOP,
    CommandSink,
    ControlStage,
    DrivingCommand,
    Frame,
    FrameSource,
    LanePerceptionResult,
    NeutralController,
    NullCommandSink,
    OverlayStage,
    PassThroughOverlay,
    PassThroughPerception,
    PerceptionStage,
    RunSummary,
    clamp_command,
)
from autonomous_rc_car.controller import DrivingController
from autonomous_rc_car.overlay import LaneOverlayRenderer
from autonomous_rc_car.perception import LaneDetector
from autonomous_rc_car.pipeline import Pipeline
from autonomous_rc_car.recorder import RunRecorder, make_unique_run_dir
from autonomous_rc_car.sources import VideoFileSource

__all__ = [
    "CommandSink",
    "ConfigError",
    "ControlConfig",
    "ControlStage",
    "DrivingCommand",
    "DrivingController",
    "Frame",
    "FrameSource",
    "LaneDetector",
    "LaneOverlayRenderer",
    "LanePerceptionResult",
    "NEUTRAL_STOP",
    "NeutralController",
    "NullCommandSink",
    "OverlayStage",
    "PassThroughOverlay",
    "PassThroughPerception",
    "PerceptionConfig",
    "PerceptionStage",
    "Pipeline",
    "PipelineConfig",
    "RunConfig",
    "RunRecorder",
    "RunSummary",
    "VideoFileSource",
    "clamp_command",
    "load_config",
    "make_unique_run_dir",
]
