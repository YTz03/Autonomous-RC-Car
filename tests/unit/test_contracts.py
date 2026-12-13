"""Unit tests for contracts, command clamping, and neutral default stages."""

from __future__ import annotations

import numpy as np

from autonomous_rc_car.core_pipeline.contracts import (
    NEUTRAL_STOP,
    DrivingCommand,
    Frame,
    NeutralController,
    NullCommandSink,
    PassThroughOverlay,
    PassThroughPerception,
    clamp_command,
)


def test_clamp_command_bounds_and_nonfinite() -> None:
    assert clamp_command(DrivingCommand(wheel=-15.0, speed=150.0, state="RUN")) == DrivingCommand(
        wheel=0.0, speed=100.0, state="RUN"
    )
    assert clamp_command(DrivingCommand(wheel=120.0, speed=-5.0, state="RUN")) == DrivingCommand(
        wheel=100.0, speed=0.0, state="RUN"
    )
    assert clamp_command(DrivingCommand(wheel=float("nan"), speed=40.0, state="RUN")) == DrivingCommand(
        wheel=50.0, speed=0.0, state="SAFE_STOP"
    )
    assert clamp_command(DrivingCommand(wheel=50.0, speed=float("inf"), state="RUN")) == DrivingCommand(
        wheel=50.0, speed=0.0, state="SAFE_STOP"
    )


def test_neutral_default_stages_and_null_sink() -> None:
    img = np.full((24, 32, 3), 120, dtype=np.uint8)
    frame = Frame(image=img, frame_index=0, timestamp_s=0.0)

    perception = PassThroughPerception().process(frame)
    assert perception.valid is False
    assert perception.confidence == 0.0

    cmd = NeutralController().update(perception, frame.timestamp_s)
    assert cmd == DrivingCommand(wheel=50.0, speed=0.0, state="NEUTRAL")

    out_img = PassThroughOverlay().render(frame, perception, cmd)
    assert out_img.shape == img.shape
    assert np.array_equal(out_img, img)
    assert out_img is not img

    sink = NullCommandSink()
    sink.send(cmd)
    assert sink.last_command == cmd
    sink.stop()
    assert sink.stopped is True
    assert sink.last_command == NEUTRAL_STOP
    assert len(sink.history) == 2
    sink.close()
    assert sink.closed is True
