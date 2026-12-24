"""Low-latency latest-frame RTSP camera FrameSource, diagnostics, and deadlock-free shutdown."""

from __future__ import annotations

import errno
import math
import os
import socket
import sys
import threading
import time
from typing import Any, Callable
from urllib.parse import urlsplit

import cv2
import numpy as np

from autonomous_rc_car.car_bridge.rtsp import RtspCapture
from autonomous_rc_car.core_pipeline.config import CarConfig
from autonomous_rc_car.core_pipeline.contracts import Frame


def _format_tcp_error(url: str, exc: OSError) -> str:
    if isinstance(exc, ConnectionRefusedError) or exc.errno == errno.ECONNREFUSED:
        return (
            f"Car camera connection refused for {url}: enable Docker under macOS "
            "System Settings -> Privacy & Security -> Local Network and restart Docker Desktop "
            "(also close the car's phone app if it is holding the RTSP stream)."
        )
    return (
        f"Car camera unreachable for {url} ({exc}): check that your Mac Wi-Fi is connected "
        "to the RC car network (172.16.11.1) and the car is powered on."
    )


def probe_rtsp_tcp(url: str, timeout_s: float = 1.5) -> None:
    """Fast TCP reachability pre-check for rtsp:// URLs before invoking OpenCV FFmpeg."""
    parts = urlsplit(url)
    if parts.scheme.lower() != "rtsp":
        return
    host = parts.hostname
    if not host:
        return
    port = parts.port or 554
    try:
        with socket.create_connection((host, port), timeout=timeout_s):
            return
    except OSError as exc:
        raise RuntimeError(_format_tcp_error(url, exc)) from exc


def check_car_connection(cfg: CarConfig, timeout_s: float = 2.0) -> tuple[bool, str]:
    """Run container TCP + RTSP DESCRIBE diagnostic check for --check."""
    parts = urlsplit(cfg.stream_url)
    if parts.scheme.lower() != "rtsp":
        return True, f"OK: non-RTSP stream configured ({cfg.stream_url})"
    host = parts.hostname or cfg.host
    port = parts.port or 554
    try:
        with socket.create_connection((host, port), timeout=timeout_s) as sock:
            sock.settimeout(timeout_s)
            req = (
                f"DESCRIBE {cfg.stream_url} RTSP/1.0\r\n"
                "CSeq: 1\r\n"
                "Accept: application/sdp\r\n\r\n"
            ).encode("ascii")
            sock.sendall(req)
            raw = sock.recv(1024).decode("utf-8", errors="replace")
    except OSError as exc:
        return False, _format_tcp_error(cfg.stream_url, exc)

    first_line = raw.splitlines()[0].strip() if raw.strip() else "<empty response>"
    if "200 OK" in first_line:
        return True, f"OK: {cfg.stream_url} responded {first_line}"
    return (
        False,
        f"Camera responded unexpectedly: {first_line} "
        "(close the car's phone app if it is holding the RTSP stream)",
    )


def _default_capture_factory(url: str) -> cv2.VideoCapture | RtspCapture:
    if url.lower().startswith("rtsp://"):
        try:
            return RtspCapture(url)
        except (OSError, EOFError, RuntimeError, ValueError, cv2.error) as exc:
            print(f"Fast camera receiver not usable ({exc}); using OpenCV's receiver.", file=sys.stderr)
        last_cap: cv2.VideoCapture | None = None
        for transport in ("tcp", "udp"):
            os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = f"rtsp_transport;{transport}"
            # with more decoding threads, FFmpeg holds back one picture for each of them
            cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG, [cv2.CAP_PROP_N_THREADS, 1])
            if cap.isOpened():
                try:
                    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                except Exception:
                    pass
                return cap
            if last_cap is not None:
                last_cap.release()
            last_cap = cap
        assert last_cap is not None
        return last_cap

    cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
    try:
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    except Exception:
        pass
    return cap


class CarCameraSource:
    """Background latest-frame FrameSource for the RC car's live RTSP camera."""

    def __init__(
        self,
        cfg: CarConfig | None = None,
        capture_factory: Callable[[str], Any] | None = None,
        tcp_probe: Callable[[str, float], None] | None = None,
    ) -> None:
        self.cfg = cfg or CarConfig()
        is_rtsp = self.cfg.stream_url.lower().startswith("rtsp://")
        probe_timeout = min(1.5, float(self.cfg.stream_timeout_s))
        if tcp_probe is not None:
            tcp_probe(self.cfg.stream_url, probe_timeout)
        elif capture_factory is None and is_rtsp:
            probe_rtsp_tcp(self.cfg.stream_url, probe_timeout)

        factory = capture_factory or _default_capture_factory
        self._cap = factory(self.cfg.stream_url)
        if not self._cap.isOpened():
            self._cap.release()
            hint = (
                " (disconnect the car's phone app from Wi-Fi if it is holding the single RTSP stream)"
                if is_rtsp
                else ""
            )
            raise RuntimeError(f"Failed to open car camera stream: {self.cfg.stream_url}{hint}")

        # the rate the stream reports is not the rate its pictures arrive at
        self._fps = float(self.cfg.camera_fps)
        self._start_t = time.monotonic()

        self._cond = threading.Condition()
        self._latest_img: np.ndarray | None = None
        self._has_new = False
        self._eof = False
        self._closed = False
        self._cap_released = False
        self._frames_dropped = 0
        self._first_read_t: float | None = None
        self._last_index = -1
        self._size: tuple[int, int] = (0, 0)

        self._thread = threading.Thread(
            target=self._grab_loop,
            name="rc-car-camera",
            daemon=True,
        )
        self._thread.start()

        # Allow extra cold-start time for live RTSP H.264 SPS/PPS/IDR negotiation
        first_timeout = (
            max(5.0, float(self.cfg.stream_timeout_s))
            if (capture_factory is None and is_rtsp)
            else float(self.cfg.stream_timeout_s)
        )
        deadline = time.monotonic() + first_timeout
        with self._cond:
            while not self._has_new and not self._eof and not self._closed:
                rem = deadline - time.monotonic()
                if rem <= 0.0:
                    break
                self._cond.wait(timeout=rem)
            if not self._has_new or self._latest_img is None:
                self._closed = True
                self._cond.notify_all()
                raise_err = True
            else:
                h, w = self._latest_img.shape[:2]
                self._size = (int(w), int(h))
                raise_err = False

        if raise_err:
            self.close()
            raise RuntimeError(
                f"Timed out waiting for first frame from car camera: {self.cfg.stream_url}"
            )

    @property
    def name(self) -> str:
        return "car"

    @property
    def fps(self) -> float:
        return self._fps

    @property
    def size(self) -> tuple[int, int]:
        return self._size

    @property
    def frames_dropped(self) -> int:
        with self._cond:
            return self._frames_dropped

    def _release_cap_once(self) -> None:
        with self._cond:
            if self._cap_released:
                return
            self._cap_released = True
        try:
            self._cap.release()
        except Exception:
            pass

    def _grab_loop(self) -> None:
        try:
            while True:
                with self._cond:
                    if self._closed:
                        break
                ok, img = self._cap.read()
                if not ok or img is None:
                    with self._cond:
                        self._eof = True
                        self._cond.notify_all()
                    break
                with self._cond:
                    if self._closed:
                        break
                    if self._has_new:
                        self._frames_dropped += 1
                    self._latest_img = img
                    self._has_new = True
                    self._cond.notify_all()
        finally:
            self._release_cap_once()

    def read(self) -> Frame | None:
        """Return newest unseen Frame, or None on close/EOF/stream_timeout_s."""
        deadline = time.monotonic() + float(self.cfg.stream_timeout_s)
        with self._cond:
            while not self._has_new and not self._eof and not self._closed:
                rem = deadline - time.monotonic()
                if rem <= 0.0:
                    return None
                self._cond.wait(timeout=rem)
            if self._closed or not self._has_new or self._latest_img is None:
                return None
            img = self._latest_img
            self._has_new = False
            now = time.monotonic()
            if self._first_read_t is None:
                self._first_read_t = now
            # the picture's place in the video, so that missing pictures leave a gap
            due = math.ceil((now - self._first_read_t) * self._fps) - 1
            idx = self._last_index = max(self._last_index + 1, due)
            ts = max(0.0, now - self._start_t)
            return Frame(image=img, frame_index=idx, timestamp_s=ts)

    def close(self) -> None:
        """Idempotently stop background capture thread and release VideoCapture safely."""
        with self._cond:
            self._closed = True
            self._cond.notify_all()
        thread = getattr(self, "_thread", None)
        is_real_cap = isinstance(self._cap, cv2.VideoCapture)
        if thread is not None and thread.is_alive():
            thread.join(timeout=1.0 if is_real_cap else 0.15)
        if thread is None or not thread.is_alive():
            self._release_cap_once()
        elif not is_real_cap:
            self._release_cap_once()
            thread.join(timeout=0.5)
