"""Source-agnostic sequential driving pipeline loop."""

from __future__ import annotations

import math
import threading
import time

from autonomous_rc_car.core_pipeline.contracts import (
    CommandSink,
    ControlStage,
    FrameSource,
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
    ) -> None:
        if max_duration_s is not None and not (math.isfinite(max_duration_s) and max_duration_s > 0.0):
            raise ValueError(f"max_duration_s must be > 0 or None, got {max_duration_s!r}")
        if not (math.isfinite(default_fps) and default_fps > 0.0):
            raise ValueError(f"default_fps must be > 0, got {default_fps!r}")

        self.source = source
        self.sink = sink
        self.perception: PerceptionStage = perception or PassThroughPerception()
        self.control: ControlStage = control or NeutralController()
        self.overlay: OverlayStage = overlay or PassThroughOverlay()
        self.recorder = recorder
        self.max_duration_s = max_duration_s

        raw_fps = float(source.fps)
        source_invalid_fps = not (math.isfinite(raw_fps) and raw_fps > 0.0)
        self.effective_fps = float(default_fps) if source_invalid_fps else raw_fps
        self.fps_fallback_used = bool(
            getattr(source, "fps_fallback_used", False) or source_invalid_fps
        )

    def run(self, stop_event: threading.Event | None = None) -> RunSummary:
        """Run the pipeline until EOF, duration limit, stop_event, or error."""
        frames = 0
        last_timestamp_s = 0.0
        stopped_reason = "eof"
        wall_start = time.monotonic()
        raised_exc: BaseException | None = None

        try:
            while True:
                if stop_event is not None and stop_event.is_set():
                    stopped_reason = "stopped"
                    break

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
                    self.recorder.write_frame(frame, vis, cmd)

                frames += 1
                last_timestamp_s = frame.timestamp_s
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
