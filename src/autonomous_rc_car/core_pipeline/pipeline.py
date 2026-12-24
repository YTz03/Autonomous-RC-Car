"""Source-agnostic sequential driving pipeline loop."""

from __future__ import annotations

import math
import threading
import time
from typing import Any, Callable

import numpy as np

from autonomous_rc_car.core_pipeline.contracts import (
    CommandSink,
    ControlStage,
    DrivingCommand,
    Frame,
    FrameSource,
    LanePerceptionResult,
    NeutralController,
    OverlayStage,
    PassThroughOverlay,
    PassThroughPerception,
    PerceptionStage,
    RunSummary,
    clamp_command,
)
from autonomous_rc_car.core_pipeline.recorder import RunRecorder


class Pipeline:
    """Executes source -> perception -> control -> sink -> overlay -> recorder."""

    def __init__(
        self,
        source: FrameSource,
        sink: CommandSink,
        perception: PerceptionStage | None = None,
        control: ControlStage | None = None,
        overlay: OverlayStage | None = None,
        recorder: RunRecorder | None = None,
        max_duration_s: float | None = None,
        default_fps: float = 30.0,
        frame_callback: Callable[[np.ndarray, Frame, LanePerceptionResult, DrivingCommand], Any] | None = None,
        realtime_fps: float | None = None,
    ) -> None:
        if max_duration_s is not None and not (math.isfinite(max_duration_s) and max_duration_s > 0.0):
            raise ValueError(f"max_duration_s must be > 0 or None, got {max_duration_s!r}")
        if not (math.isfinite(default_fps) and default_fps > 0.0):
            raise ValueError(f"default_fps must be > 0, got {default_fps!r}")
        if realtime_fps is not None and not (math.isfinite(realtime_fps) and realtime_fps > 0.0):
            raise ValueError(f"realtime_fps must be > 0 or None, got {realtime_fps!r}")

        self.source = source
        self.sink = sink
        self.perception: PerceptionStage = perception or PassThroughPerception()
        self.control: ControlStage = control or NeutralController()
        self.overlay: OverlayStage = overlay or PassThroughOverlay()
        self.recorder = recorder
        self.max_duration_s = max_duration_s
        self.frame_callback = frame_callback
        self.realtime_fps = float(realtime_fps) if realtime_fps is not None else None

        raw_fps = float(source.fps)
        source_invalid_fps = not (math.isfinite(raw_fps) and raw_fps > 0.0)
        self.effective_fps = float(default_fps) if source_invalid_fps else raw_fps
        self.fps_fallback_used = bool(
            getattr(source, "fps_fallback_used", False) or source_invalid_fps
        )

    def run(self, stop_event: threading.Event | None = None) -> RunSummary:
        """Run the pipeline until EOF, duration limit, stop_event, or error."""
        frames = 0
        last_frame: Frame | None = None  # last one recorded
        last_timestamp_s = 0.0
        stopped_reason = "eof"
        wall_start = time.monotonic()
        raised_exc: BaseException | None = None

        try:
            while True:
                if stop_event is not None and stop_event.is_set():
                    stopped_reason = "stopped"
                    break

                if self.realtime_fps is not None and hasattr(self.source, "keep_up"):
                    self.source.keep_up(time.monotonic() - wall_start)
                frame = self.source.read()
                if frame is None:
                    stopped_reason = "eof"
                    break

                if self.max_duration_s is not None and frame.timestamp_s >= self.max_duration_s:
                    stopped_reason = "duration_limit"
                    break

                perception_res = self.perception.process(frame)
                raw_cmd = self.control.update(perception_res, frame.timestamp_s)
                cmd = clamp_command(raw_cmd)
                self.sink.send(cmd)
                vis = self.overlay.render(frame, perception_res, cmd)

                if self.recorder is not None:
                    if last_frame is not None:  # repeats for passed pictures keep the videos at real speed
                        for index in range(last_frame.frame_index + 1, frame.frame_index):
                            share = (index - last_frame.frame_index) / (frame.frame_index - last_frame.frame_index)
                            passed_s = last_frame.timestamp_s + share * (frame.timestamp_s - last_frame.timestamp_s)
                            self.recorder.record_skipped_frame(Frame(last_frame.image, index, round(passed_s, 6)))
                    self.recorder.write_frame(frame, vis, cmd)
                    last_frame = frame

                if self.frame_callback is not None:
                    try:
                        self.frame_callback(vis, frame, perception_res, cmd)
                    except Exception:
                        pass

                frames += 1
                last_timestamp_s = frame.timestamp_s

                if self.realtime_fps is not None:
                    target_t = wall_start + (frames / self.realtime_fps)
                    if hasattr(self.source, "keep_up"):
                        # a simulator: one of its seconds is one second on the clock
                        target_t = wall_start + frame.timestamp_s + 1.0 / self.realtime_fps
                    rem = target_t - time.monotonic()
                    if rem > 0.0:
                        if stop_event is not None:
                            if stop_event.wait(rem):
                                stopped_reason = "stopped"
                                break
                        else:
                            time.sleep(rem)
        except BaseException as exc:
            stopped_reason = "error"
            raised_exc = exc
        finally:
            wall_elapsed = max(time.monotonic() - wall_start, 1e-9)
            summary = RunSummary(
                source=self.source.name,
                frames=frames,
                duration_s=last_timestamp_s,
                mean_fps=frames / wall_elapsed,
                source_fps=self.effective_fps,
                fps_fallback_used=self.fps_fallback_used,
                stopped_reason=stopped_reason,
                run_dir=str(self.recorder.run_dir) if self.recorder is not None else None,
            )
            try:
                self.sink.stop()
            finally:
                try:
                    self.source.close()
                finally:
                    if self.recorder is not None:
                        self.recorder.close(summary)

        if raised_exc is not None:
            raise raised_exc
        return summary
