"""Integration tests for VideoFileSource, Pipeline, RunRecorder, and safety invariants."""

from __future__ import annotations

import csv
import json
import threading
import time
from pathlib import Path

import cv2
import numpy as np
import pytest

from autonomous_rc_car.core_pipeline.contracts import (
    NEUTRAL_STOP,
    DrivingCommand,
    Frame,
    LanePerceptionResult,
    NullCommandSink,
)
from autonomous_rc_car.core_pipeline.pipeline import Pipeline
from autonomous_rc_car.core_pipeline.recorder import RunRecorder, make_unique_run_dir
from autonomous_rc_car.core_pipeline.sources import VideoFileSource

SAMPLE_VIDEO = Path("tests/data/videos/4.mp4")


class SyntheticSource:
    """In-memory FrameSource for testing source-agnostic behavior and fallbacks."""

    def __init__(self, n_frames: int = 10, fps: float = 20.0, size: tuple[int, int] = (160, 120)):
        self._n_frames = n_frames
        self._fps = fps
        self._size = size
        self._idx = 0
        self.closed = False

    @property
    def name(self) -> str:
        return "synthetic"

    @property
    def fps(self) -> float:
        return self._fps

    @property
    def size(self) -> tuple[int, int]:
        return self._size

    def read(self) -> Frame | None:
        if self._idx >= self._n_frames:
            return None
        w, h = self._size
        img = np.full((h, w, 3), self._idx * 10 % 255, dtype=np.uint8)
        eff_fps = self._fps if self._fps > 0 else 30.0
        frame = Frame(image=img, frame_index=self._idx, timestamp_s=self._idx / eff_fps)
        self._idx += 1
        return frame

    def close(self) -> None:
        self.closed = True


def _write_synthetic_mp4(path: Path, n_frames: int = 4, fps: float = 10.0) -> None:
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (64, 48))
    assert writer.isOpened()
    for i in range(n_frames):
        writer.write(np.full((48, 64, 3), i * 30, dtype=np.uint8))
    writer.release()


def test_end_to_end_sample_video_parity_and_throughput(tmp_path: Path) -> None:
    source = VideoFileSource(SAMPLE_VIDEO, realtime=False)
    sink = NullCommandSink()
    run_dir = make_unique_run_dir(tmp_path, source.name)
    recorder = RunRecorder(run_dir=run_dir, fps=source.fps, size=source.size, config_snapshot={})

    summary = Pipeline(source=source, sink=sink, recorder=recorder).run()

    assert summary.frames == 818
    assert summary.stopped_reason == "eof"
    assert summary.fps_fallback_used is False
    assert abs(summary.source_fps - 25.04) < 0.05
    assert summary.mean_fps >= 2.0 * summary.source_fps
    assert sink.stopped is True
    assert sink.last_command == NEUTRAL_STOP

    with (run_dir / "log.csv").open("r", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    assert rows[0] == ["time", "frame", "wheel", "speed"]
    assert len(rows) == 819
    assert rows[1][1] == "0"
    assert rows[-1][1] == "817"

    for name in ("raw.mp4", "overlay.mp4"):
        cap = cv2.VideoCapture(str(run_dir / name))
        assert int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) == 818
        assert int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) == 848
        assert int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) == 478
        cap.release()

    meta = json.loads((run_dir / "meta.json").read_text(encoding="utf-8"))
    assert meta["frames"] == 818


def test_realtime_pacing_on_short_video(tmp_path: Path) -> None:
    vid = tmp_path / "short.mp4"
    _write_synthetic_mp4(vid, n_frames=4, fps=10.0)
    source = VideoFileSource(vid, realtime=True)
    t0 = time.monotonic()
    summary = Pipeline(source=source, sink=NullCommandSink()).run()
    elapsed = time.monotonic() - t0
    assert summary.frames == 4
    assert elapsed >= 0.25


def test_interchangeable_synthetic_source_and_fps_fallback(tmp_path: Path) -> None:
    class CustomPerception:
        def process(self, frame: Frame) -> LanePerceptionResult:
            return LanePerceptionResult(valid=True, confidence=0.9, offset_m=0.02)

    class CustomControl:
        def update(self, perception: LanePerceptionResult, timestamp_s: float) -> DrivingCommand:
            return DrivingCommand(wheel=56.0, speed=42.0, state="RUN")

    src = SyntheticSource(n_frames=5, fps=0.0, size=(128, 96))
    sink = NullCommandSink()
    run_dir = make_unique_run_dir(tmp_path, src.name)
    rec = RunRecorder(run_dir=run_dir, fps=25.0, size=src.size, config_snapshot={})

    summary = Pipeline(
        source=src,
        sink=sink,
        perception=CustomPerception(),
        control=CustomControl(),
        recorder=rec,
        default_fps=25.0,
    ).run()

    assert summary.frames == 5
    assert summary.source_fps == 25.0
    assert summary.fps_fallback_used is True
    assert src.closed is True
    assert sink.history[0] == DrivingCommand(wheel=56.0, speed=42.0, state="RUN")
    assert sink.last_command == NEUTRAL_STOP


def test_bounds_clamping_duration_limit_stop_event_and_error_cleanup(tmp_path: Path) -> None:
    class BadBoundsControl:
        def __init__(self) -> None:
            self.calls = 0

        def update(self, perception: LanePerceptionResult, timestamp_s: float) -> DrivingCommand:
            self.calls += 1
            if self.calls == 1:
                return DrivingCommand(wheel=140.0, speed=-10.0, state="RUN")
            return DrivingCommand(wheel=float("nan"), speed=80.0, state="RUN")

    src = SyntheticSource(n_frames=20, fps=10.0)
    sink = NullCommandSink()
    run_dir = make_unique_run_dir(tmp_path, src.name)
    rec = RunRecorder(run_dir=run_dir, fps=10.0, size=src.size, config_snapshot={})

    summary = Pipeline(
        source=src,
        sink=sink,
        control=BadBoundsControl(),
        recorder=rec,
        max_duration_s=0.3,
    ).run()

    assert summary.frames == 3
    assert summary.stopped_reason == "duration_limit"
    assert sink.history[0] == DrivingCommand(wheel=100.0, speed=0.0, state="RUN")
    assert sink.history[1] == DrivingCommand(wheel=50.0, speed=0.0, state="SAFE_STOP")
    assert sink.last_command == NEUTRAL_STOP

    with (run_dir / "log.csv").open("r", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    assert len(rows) == 4

    # Test stop_event interruption
    stop_evt = threading.Event()
    stop_evt.set()
    sink2 = NullCommandSink()
    s2 = Pipeline(source=SyntheticSource(n_frames=5, fps=10.0), sink=sink2).run(stop_event=stop_evt)
    assert s2.frames == 0
    assert s2.stopped_reason == "stopped"
    assert sink2.last_command == NEUTRAL_STOP

    # Test mid-run exception guarantees sink.stop(), source.close(), and finalized recordings
    class BoomPerception:
        def __init__(self) -> None:
            self.count = 0

        def process(self, frame: Frame) -> LanePerceptionResult:
            self.count += 1
            if self.count == 3:
                raise RuntimeError("boom")
            return LanePerceptionResult()

    src3 = SyntheticSource(n_frames=10, fps=10.0)
    sink3 = NullCommandSink()
    run_dir3 = make_unique_run_dir(tmp_path, "err")
    rec3 = RunRecorder(run_dir=run_dir3, fps=10.0, size=src3.size, config_snapshot={})

    with pytest.raises(RuntimeError, match="boom"):
        Pipeline(source=src3, sink=sink3, perception=BoomPerception(), recorder=rec3).run()

    assert src3.closed is True
    assert sink3.stopped is True
    assert sink3.last_command == NEUTRAL_STOP
    meta = json.loads((run_dir3 / "meta.json").read_text(encoding="utf-8"))
    assert meta["frames"] == 2
    assert meta["stopped_reason"] == "error"
