"""End-to-end offline loopback integration tests for 005-car-bridge."""

from __future__ import annotations

import csv
import socket
import threading
import time
from pathlib import Path

import cv2
import pytest

from autonomous_rc_car.car_bridge import camera as camera_module
from autonomous_rc_car.car_bridge.actuator import RCCarActuator
from autonomous_rc_car.car_bridge.camera import CarCameraSource
from autonomous_rc_car.car_bridge.manual import run_terminal_manual
from autonomous_rc_car.cli import main
from autonomous_rc_car.core_pipeline.config import CarConfig, ControlConfig, PerceptionConfig, load_config
from autonomous_rc_car.core_pipeline.pipeline import Pipeline
from autonomous_rc_car.core_pipeline.recorder import RunRecorder, make_unique_run_dir
from autonomous_rc_car.driving_controller import DrivingController, real_car
from autonomous_rc_car.lane_perception.road_detector import RoadDetector
from autonomous_rc_car.lane_perception.overlay import LaneOverlayRenderer


class _PacedVideoCapture:
    """Wraps a real FPV mp4 so CarCameraSource delivers paced frames without skipping."""

    def __init__(self, path: str, max_frames: int = 45, interval_s: float = 0.012) -> None:
        self._cap = cv2.VideoCapture(path)
        self._max_frames = max_frames
        self._interval_s = interval_s
        self._count = 0

    def isOpened(self) -> bool:
        return self._cap.isOpened()

    def get(self, prop: int) -> float:
        return float(self._cap.get(prop))

    def read(self):
        if self._count >= self._max_frames:
            return False, None
        time.sleep(self._interval_s)
        ok, img = self._cap.read()
        if ok:
            self._count += 1
        return ok, img

    def release(self) -> None:
        self._cap.release()


def test_car_bridge_autonomous_loopback_and_dry_run(tmp_path: Path) -> None:
    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx.bind(("127.0.0.1", 0))
    port = rx.getsockname()[1]
    rx.settimeout(0.05)

    try:
        car_cfg = CarConfig(
            stream_url="tests/data/videos/4.mp4",
            host="127.0.0.1",
            port=port,
            send_hz=40.0,
            watchdog_timeout_s=0.40,
            stream_timeout_s=1.0,
            stop_burst_count=5,
            stop_burst_interval_s=0.003,
        )
        source = CarCameraSource(
            car_cfg,
            capture_factory=lambda p: _PacedVideoCapture(p, max_frames=40, interval_s=0.025),
        )
        sink = RCCarActuator(car_cfg, dry_run=False)
        run_dir = make_unique_run_dir(tmp_path, source.name)
        recorder = RunRecorder(run_dir=run_dir, fps=source.fps, size=source.size, config_snapshot={})

        summary = Pipeline(
            source=source,
            sink=sink,
            perception=RoadDetector(PerceptionConfig()),
            control=DrivingController(ControlConfig(), real_car(car_cfg)),
            overlay=LaneOverlayRenderer(debug_overlay=False, show_controls=True),
            recorder=recorder,
        ).run()
        sink.close()

        assert summary.frames >= 25
        assert summary.mean_fps >= 30.0

        received: list[bytes] = []
        while True:
            try:
                data, _ = rx.recvfrom(64)
                received.append(data)
            except TimeoutError:
                break

        assert len(received) >= summary.frames
        for pkt in received:
            assert len(pkt) == 16
            assert pkt[14] == (pkt[9] ^ pkt[10] ^ pkt[11])
        assert any(pkt[10] > car_cfg.throttle_stop for pkt in received)
        assert sum(1 for pkt in received if pkt[9] == 128 and pkt[10] == 128) >= 5

        with (run_dir / "log.csv").open("r", encoding="utf-8") as fh:
            rows = list(csv.reader(fh))
        assert len(rows) == summary.frames + 1

        cap = cv2.VideoCapture(str(run_dir / "overlay.mp4"))
        assert int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) == summary.frames
        cap.release()

        # Dry-run sends ZERO UDP packets while recording 1:1 artifacts
        dry_source = CarCameraSource(
            car_cfg,
            capture_factory=lambda p: _PacedVideoCapture(p, max_frames=20, interval_s=0.025),
        )
        dry_sink = RCCarActuator(car_cfg, dry_run=True)
        dry_dir = make_unique_run_dir(tmp_path, "car_dry")
        dry_rec = RunRecorder(run_dir=dry_dir, fps=dry_source.fps, size=dry_source.size, config_snapshot={})
        dry_summary = Pipeline(
            source=dry_source,
            sink=dry_sink,
            perception=RoadDetector(PerceptionConfig()),
            control=DrivingController(ControlConfig(), real_car(car_cfg)),
            overlay=LaneOverlayRenderer(),
            recorder=dry_rec,
        ).run()
        dry_sink.close()
        assert dry_summary.frames >= 10
        assert dry_sink.packets_sent == 0
        with pytest.raises(TimeoutError):
            rx.recvfrom(64)
    finally:
        rx.close()


class _LiveCapture(_PacedVideoCapture):
    """25 pictures per second with a 0.4 s pause after the first second, like a stalling stream."""

    def __init__(self, path: str) -> None:
        super().__init__(path, max_frames=55, interval_s=0.0)
        self._due: float | None = None

    def get(self, prop: int) -> float:
        return 30.0 if prop == cv2.CAP_PROP_FPS else super().get(prop)  # what the car claims

    def read(self):
        if self._due is None:
            self._due = time.monotonic()
        self._due += 0.44 if self._count == 25 else 0.04
        time.sleep(max(0.0, self._due - time.monotonic()))
        return super().read()


def _assert_video_lasts_as_long_as_the_drive(run_dir: Path) -> None:
    with (run_dir / "log.csv").open("r", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    drive_s = float(rows[-1]["time"]) - float(rows[0]["time"])
    assert drive_s >= 1.8
    for name in ("raw.mp4", "overlay.mp4"):
        cap = cv2.VideoCapture(str(run_dir / name))
        count, fps = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)), float(cap.get(cv2.CAP_PROP_FPS))
        cap.release()
        assert count == len(rows)
        assert abs(count / fps - drive_s) <= 0.2
        assert fps == pytest.approx(25.0)


def test_autonomous_recording_lasts_as_long_as_the_drive(tmp_path: Path) -> None:
    car_cfg = CarConfig(stream_url="tests/data/videos/4.mp4")
    source = CarCameraSource(car_cfg, capture_factory=_LiveCapture)
    sink = RCCarActuator(car_cfg, dry_run=True)
    run_dir = make_unique_run_dir(tmp_path, source.name)
    recorder = RunRecorder(run_dir=run_dir, fps=source.fps, size=source.size, config_snapshot={})
    Pipeline(
        source=source,
        sink=sink,
        perception=RoadDetector(PerceptionConfig()),
        control=DrivingController(ControlConfig(), real_car(car_cfg)),
        overlay=LaneOverlayRenderer(),
        recorder=recorder,
    ).run()
    sink.close()
    _assert_video_lasts_as_long_as_the_drive(run_dir)


def test_manual_recording_lasts_as_long_as_the_drive(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(camera_module, "_default_capture_factory", _LiveCapture)
    cfg = load_config(
        cli_overrides={"runs_dir": str(tmp_path)}, car_overrides={"stream_url": "tests/data/videos/4.mp4"}
    )
    assert run_terminal_manual(cfg, dry_run=True, max_duration_s=2.4) == 0
    (run_dir,) = tmp_path.iterdir()
    _assert_video_lasts_as_long_as_the_drive(run_dir)


def test_cli_manual_stream_url_and_check() -> None:
    rc_ok = main(["--manual", "--no-camera", "--dry-run", "--max-duration", "0.15", "--no-record"])
    assert rc_ok == 0

    rc_stream = main(
        [
            "--source",
            "car",
            "--dry-run",
            "--stream-url",
            "tests/data/videos/4.mp4",
            "--max-duration",
            "0.2",
            "--no-record",
        ]
    )
    assert rc_stream == 0

    # --check against loopback mock RTSP 200 OK server -> 0; closed port -> 1
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]

    def _serve() -> None:
        conn, _ = srv.accept()
        with conn:
            conn.recv(1024)
            conn.sendall(b"RTSP/1.0 200 OK\r\nCSeq: 1\r\n\r\n")
        srv.close()

    t = threading.Thread(target=_serve, daemon=True)
    t.start()
    rc_check_ok = main(["--check", "--stream-url", f"rtsp://127.0.0.1:{port}/live/ch00_1"])
    t.join(timeout=1.0)
    assert rc_check_ok == 0

    rc_check_fail = main(["--check", "--stream-url", f"rtsp://127.0.0.1:{port}/live/ch00_1"])
    assert rc_check_fail == 1

    rc_bad = main(["--source", "sim", "--manual"])
    assert rc_bad != 0
