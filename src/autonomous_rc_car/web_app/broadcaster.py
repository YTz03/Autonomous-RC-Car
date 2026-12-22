"""Thread-safe latest-frame JPEG broadcaster for MJPEG live streaming."""

from __future__ import annotations

import threading
from typing import Iterator

import cv2
import numpy as np

_MAX_STREAM_WIDTH = 640


def _make_idle_jpeg(width: int = 320, height: int = 180) -> bytes:
    img = np.zeros((height, width, 3), dtype=np.uint8)
    img[:] = (24, 28, 36)
    cv2.putText(
        img,
        "STANDBY - NO ACTIVE FEED",
        (36, height // 2),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.52,
        (170, 180, 195),
        1,
        cv2.LINE_AA,
    )
    ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 75])
    return bytes(buf) if ok else b""


class FrameBroadcaster:
    """Latest-slot JPEG broadcaster that never blocks the real-time driving loop."""

    def __init__(self, jpeg_quality: int = 80) -> None:
        self._quality = max(30, min(95, int(jpeg_quality)))
        self._cond = threading.Condition()
        self._seq = 0
        self._jpeg: bytes | None = None
        self._idle_jpeg = _make_idle_jpeg()

    def publish_bgr(self, image: np.ndarray) -> None:
        """Encode BGR image to JPEG and publish to latest-frame slot."""
        height, width = image.shape[:2]
        if width > _MAX_STREAM_WIDTH:  # the browser view does not need the full camera frame
            size = (_MAX_STREAM_WIDTH, round(height * _MAX_STREAM_WIDTH / width))
            image = cv2.resize(image, size, interpolation=cv2.INTER_AREA)
        ok, buf = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), self._quality])
        if not ok:
            return
        self.publish_jpeg(bytes(buf))

    def publish_jpeg(self, jpeg_bytes: bytes) -> None:
        """Publish pre-encoded JPEG bytes to latest-frame slot."""
        with self._cond:
            self._jpeg = jpeg_bytes
            self._seq += 1
            self._cond.notify_all()

    def latest(self) -> tuple[int, bytes | None]:
        """Return (sequence_number, latest_jpeg_bytes_or_none)."""
        with self._cond:
            return self._seq, self._jpeg

    def wait_next(self, last_seq: int, timeout_s: float = 1.0) -> tuple[int, bytes | None]:
        """Wait up to timeout_s for sequence > last_seq."""
        with self._cond:
            if self._seq == last_seq:
                self._cond.wait(timeout=timeout_s)
            return self._seq, self._jpeg

    def mjpeg_stream(
        self,
        stop_event: threading.Event | None = None,
        *,
        max_frames: int | None = None,
    ) -> Iterator[bytes]:
        """Yield multipart/x-mixed-replace MJPEG frames with idle placeholder fallback."""
        last_seq = -1
        emitted = 0
        while True:
            if stop_event is not None and stop_event.is_set():
                break
            seq, frame_bytes = self.wait_next(last_seq, timeout_s=0.5)
            payload = frame_bytes if frame_bytes is not None else self._idle_jpeg
            last_seq = seq
            if payload:
                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n"
                    + f"Content-Length: {len(payload)}\r\n\r\n".encode("ascii")
                    + payload
                    + b"\r\n"
                )
                emitted += 1
                if max_frames is not None and emitted >= max_frames:
                    break
