"""FrameSource implementations for autonomous_rc_car."""

from __future__ import annotations

import math
import time
from pathlib import Path

import cv2
import numpy as np

from autonomous_rc_car.core_pipeline.contracts import Frame


class VideoFileSource:
    """Sequential recorded-video FrameSource with native FPS/resolution preservation."""

    def __init__(
        self,
        path: str | Path,
        realtime: bool = False,
        default_fps: float = 30.0,
    ) -> None:
        if not (math.isfinite(default_fps) and default_fps > 0):
            raise ValueError(f"default_fps must be > 0, got {default_fps!r}")

        self._path = Path(path)
        if not self._path.exists() or not self._path.is_file():
            raise FileNotFoundError(f"Video file not found: {self._path}")

        cap = cv2.VideoCapture(str(self._path))
        if not cap.isOpened():
            cap.release()
            raise ValueError(f"Could not open video file: {self._path}")

        ok, first_frame = cap.read()
        if not ok or first_frame is None or first_frame.size == 0:
            cap.release()
            raise ValueError(f"Video file is empty or unreadable: {self._path}")

        raw_fps = float(cap.get(cv2.CAP_PROP_FPS))
        if math.isfinite(raw_fps) and raw_fps > 0.0:
            self._fps = raw_fps
            self._fps_fallback_used = False
        else:
            self._fps = float(default_fps)
            self._fps_fallback_used = True

        height, width = first_frame.shape[:2]
        self._size = (int(width), int(height))
        self._cap = cap
        self._pending_first: np.ndarray | None = first_frame
        self._realtime = bool(realtime)
        self._frame_index = 0
        self._start_monotonic: float | None = None
        self._closed = False

    @property
    def name(self) -> str:
        return "video"

    @property
    def fps(self) -> float:
        return self._fps

    @property
    def fps_fallback_used(self) -> bool:
        return self._fps_fallback_used

    @property
    def size(self) -> tuple[int, int]:
        return self._size

    def read(self) -> Frame | None:
        """Read next frame in sequence, or return None on EOF."""
        if self._closed:
            return None

        if self._pending_first is not None:
            image = self._pending_first
            self._pending_first = None
        else:
            ok, image = self._cap.read()
            if not ok or image is None:
                return None

        idx = self._frame_index
        timestamp_s = idx / self._fps

        if self._realtime:
            if self._start_monotonic is None:
                self._start_monotonic = time.monotonic()
            target_t = self._start_monotonic + timestamp_s
            remaining = target_t - time.monotonic()
            if remaining > 0.0:
                time.sleep(remaining)

        self._frame_index += 1
        return Frame(image=image, frame_index=idx, timestamp_s=timestamp_s)

    def close(self) -> None:
        """Release underlying VideoCapture (idempotent)."""
        if not self._closed:
            self._closed = True
            self._pending_first = None
            self._cap.release()
