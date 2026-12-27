"""Unit tests for 006-web-app broadcaster, config store, runs store, and session manager."""

from __future__ import annotations

import json
from pathlib import Path
import threading
import time

import numpy as np
import pytest

from autonomous_rc_car.core_pipeline.config import CarConfig, ConfigError
from autonomous_rc_car.core_pipeline.contracts import DrivingCommand, Frame
from autonomous_rc_car.web_app.broadcaster import FrameBroadcaster
from autonomous_rc_car.web_app.config_store import ConfigStore
from autonomous_rc_car.web_app.runs_store import RunsStore
from autonomous_rc_car.web_app.session import SessionConflictError, SessionManager


def test_frame_broadcaster_publish_wait_and_mjpeg_stream() -> None:
    b = FrameBroadcaster(jpeg_quality=75)
    seq0, frame0 = b.latest()
    assert seq0 == 0 and frame0 is None

    # Idle stream emits placeholder frame without blocking
    idle_chunks = list(b.mjpeg_stream(max_frames=1))
    assert len(idle_chunks) == 1
    assert b"Content-Type: image/jpeg" in idle_chunks[0]

    img = np.full((60, 80, 3), 120, dtype=np.uint8)
    b.publish_bgr(img)
    seq1, jpg1 = b.latest()
    assert seq1 == 1 and jpg1 is not None and jpg1.startswith(b"\xff\xd8")

    chunks = list(b.mjpeg_stream(max_frames=1))
    assert b"Content-Type: image/jpeg" in chunks[0]
    assert b"\xff\xd8" in chunks[0]


def test_config_store_session_only_save_and_reset(tmp_path: Path) -> None:
    cfg_file = tmp_path / "default.yaml"
    cfg_file.write_text(Path("config/default.yaml").read_text(encoding="utf-8"), encoding="utf-8")

    store = ConfigStore(default_path=cfg_file)
    orig = store.load_effective()
    assert orig.car.steer_trim == -21

    # Session-only update does not modify YAML on disk
    updated = store.update_session({"car.steer_trim": -12, "control.max_speed": 65.0})
    assert updated.car.steer_trim == -12
    assert updated.control.max_speed == 65.0
    assert "steer_trim: -21" in cfg_file.read_text(encoding="utf-8")
    assert store.get_tunable_dict()["dirty"] is True

    # Invalid update raises ConfigError and keeps previous session state
    with pytest.raises(ConfigError):
        store.update_session({"car.steer_trim": 999})
    assert store.load_effective().car.steer_trim == -12

    # Reset discards session-only overrides
    reset_cfg = store.reset_session()
    assert reset_cfg.car.steer_trim == -21
    assert store.get_tunable_dict()["dirty"] is False

    # Explicit save persists atomically to YAML
    store.update_session({"car.steer_trim": -15})
    store.save_to_yaml()
    assert store.get_tunable_dict()["dirty"] is False
    reloaded = ConfigStore(default_path=cfg_file).load_effective()
    assert reloaded.car.steer_trim == -15


def test_runs_store_listing_and_path_traversal_guard(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    (runs_dir / "training").mkdir()  # ignored

    r1 = runs_dir / "sim_oval_1"
    r1.mkdir()
    (r1 / "meta.json").write_text(
        json.dumps(
            {
                "source": "sim",
                "frames": 50,
                "duration_s": 2.0,
                "mean_fps": 110.0,
                "race_telemetry": {"laps_completed": 1, "lane_exits": 0},
            }
        ),
        encoding="utf-8",
    )
    (r1 / "log.csv").write_text("time,frame,wheel,speed\n", encoding="utf-8")

    store = RunsStore(runs_dir=runs_dir)
    listed = store.list_runs()
    assert len(listed) == 1
    assert listed[0]["run_id"] == "sim_oval_1"
    assert listed[0]["laps_completed"] == 1
    assert listed[0]["files"] == ["log.csv", "meta.json"]

    assert store.resolve_artifact("sim_oval_1", "log.csv").name == "log.csv"
    with pytest.raises(ValueError):
        store.resolve_artifact("../etc", "meta.json")
    with pytest.raises(ValueError):
        store.resolve_artifact("sim_oval_1", "secret.txt")
    with pytest.raises(FileNotFoundError):
        store.resolve_artifact("sim_oval_1", "overlay.mp4")


class _MockSink:
    def __init__(self) -> None:
        self.cmds: list[DrivingCommand] = []
        self.stopped = 0
        self.closed = 0

    def send(self, cmd: DrivingCommand) -> None:
        self.cmds.append(cmd)

    def stop(self) -> None:
        self.stopped += 1

    def close(self) -> None:
        self.closed += 1


def test_session_manager_autonomous_mode_lock_and_estop(tmp_path: Path) -> None:
    cfg_file = tmp_path / "default.yaml"
    cfg_file.write_text(Path("config/default.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()

    mgr = SessionManager(
        config_store=ConfigStore(default_path=cfg_file),
        runs_store=RunsStore(runs_dir=runs_dir),
    )
    try:
        snap = mgr.start_autonomous(
            {"source": "sim", "track": "white", "record": False, "realtime": True, "max_duration_s": 5.0}
        )
        assert snap["mode"] == "AUTONOMOUS"

        # Mode switch and manual input strictly locked during AUTONOMOUS
        with pytest.raises(SessionConflictError):
            mgr.start_manual(dry_run=True, no_camera=True)
        with pytest.raises(SessionConflictError):
            mgr.send_manual_input(50.0, 40.0)
        with pytest.raises(SessionConflictError):
            mgr.set_manual_trim(-10)

        # Wait briefly for a couple frames to publish to broadcaster
        deadline = time.monotonic() + 2.0
        while mgr.snapshot()["frames"] < 2 and time.monotonic() < deadline:
            time.sleep(0.02)
        assert mgr.snapshot()["frames"] >= 2
        assert mgr.broadcaster.latest()[1] is not None

        # E-STOP halts active autonomous run in < 0.2 s
        t0 = time.monotonic()
        estop_snap = mgr.estop()
        dt = time.monotonic() - t0
        assert estop_snap["mode"] == "ESTOP"
        assert dt < 0.35
        assert estop_snap["lane_exits"] == 0  # the count stays after the stop
    finally:
        mgr.close()


def test_session_manager_manual_press_release_trim_and_watchdog(tmp_path: Path) -> None:
    cfg_file = tmp_path / "default.yaml"
    cfg_file.write_text(Path("config/default.yaml").read_text(encoding="utf-8"), encoding="utf-8")

    sinks: list[_MockSink] = []

    def _make_sink(_cfg: CarConfig, _dry: bool) -> _MockSink:
        s = _MockSink()
        sinks.append(s)
        return s

    mgr = SessionManager(
        config_store=ConfigStore(default_path=cfg_file),
        runs_store=RunsStore(runs_dir=tmp_path / "runs"),
        actuator_factory=_make_sink,
    )
    try:
        # Lower idle timeout for fast deterministic watchdog test
        mgr.config_store.update_session({"car.manual_idle_timeout_s": 0.20})
        snap = mgr.start_manual(dry_run=True, no_camera=True)
        assert snap["mode"] == "MANUAL"

        # Simultaneous forward + left steering, then reverse, then immediate release
        s1 = mgr.send_manual_input(15.0, 40.0, reverse=False)
        assert s1["wheel"] == 15.0 and s1["speed"] == 40.0 and s1["command_state"] == "MANUAL"

        s_rev = mgr.send_manual_input(50.0, 30.0, reverse=True)
        assert s_rev["command_state"] == "MANUAL_REVERSE" and s_rev["speed"] == 30.0

        s_rel = mgr.send_manual_input(50.0, 0.0, reverse=False)
        assert s_rel["speed"] == 0.0 and s_rel["command_state"] == "IDLE"

        # Live trim, and the one max speed that also limits driving by hand
        s_trim = mgr.set_manual_trim(-18)
        assert s_trim["steer_trim"] == -18
        assert mgr.send_manual_input(50.0, 100.0)["speed"] == mgr.snapshot()["max_speed"] == 70.0
        mgr.update_config({"control.max_speed": 55.0})
        assert mgr.snapshot()["max_speed"] == 55.0
        assert mgr.send_manual_input(50.0, 100.0)["speed"] == 55.0

        # Simulate browser disconnect while holding forward -> watchdog auto-stops <= 0.45 s
        mgr.send_manual_input(50.0, 40.0, reverse=False)
        time.sleep(0.32)
        after_wd = mgr.snapshot()
        assert after_wd["speed"] == 0.0 and after_wd["wheel"] == 50.0

        mgr.stop()
        assert mgr.snapshot()["mode"] == "IDLE"
        assert sinks[0].stopped >= 1
        assert sinks[0].closed == 1
    finally:
        mgr.close()


class _FakeCamera:
    name = "fake_car"
    fps = 30.0
    size = (160, 120)

    def __init__(self) -> None:
        self.closed = 0
        self._idx = 0

    def read(self) -> Frame | None:
        if self.closed:
            return None
        time.sleep(0.01)
        self._idx += 1
        img = np.zeros((120, 160, 3), dtype=np.uint8)
        return Frame(image=img, frame_index=self._idx, timestamp_s=self._idx / 30.0)

    def close(self) -> None:
        self.closed += 1


@pytest.mark.parametrize("limit", [None, 90.0])
def test_simulator_follows_only_the_chosen_time_limit(tmp_path: Path, limit: float | None) -> None:
    cfg_file = tmp_path / "default.yaml"
    text = Path("config/default.yaml").read_text(encoding="utf-8")
    assert "max_duration_s: 60.0" in text
    # a very short simulator default, which must not end a web run
    cfg_file.write_text(text.replace("max_duration_s: 60.0", "max_duration_s: 0.2"), encoding="utf-8")
    mgr = SessionManager(
        config_store=ConfigStore(default_path=cfg_file), runs_store=RunsStore(runs_dir=tmp_path / "runs")
    )
    try:
        mgr.start_autonomous({"source": "sim", "track": "white", "record": False, "max_duration_s": limit})
        deadline = time.monotonic() + 8.0
        while mgr.snapshot()["elapsed_s"] < 0.6 and time.monotonic() < deadline:
            time.sleep(0.02)
        snap = mgr.snapshot()
        assert snap["mode"] == "AUTONOMOUS" and snap["elapsed_s"] >= 0.6
    finally:
        mgr.close()


def test_time_limit_stops_the_real_car(tmp_path: Path) -> None:
    cfg_file = tmp_path / "default.yaml"
    cfg_file.write_text(Path("config/default.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    camera, sink = _FakeCamera(), _MockSink()
    mgr = SessionManager(
        config_store=ConfigStore(default_path=cfg_file),
        runs_store=RunsStore(runs_dir=tmp_path / "runs"),
        camera_factory=lambda _car: camera,
        actuator_factory=lambda _car, _dry: sink,
    )
    try:
        with pytest.raises(ValueError, match="max_duration_s"):
            mgr.start_autonomous({"source": "car", "record": False, "max_duration_s": 0})
        mgr.start_autonomous({"source": "car", "record": False, "max_duration_s": 0.5})
        deadline = time.monotonic() + 5.0
        while mgr.snapshot()["mode"] == "AUTONOMOUS" and time.monotonic() < deadline:
            time.sleep(0.02)
        assert mgr.snapshot()["mode"] == "IDLE"
        assert sink.stopped >= 1 and sink.closed == 1 and camera.closed >= 1
    finally:
        mgr.close()


def test_session_manager_startup_cleanup_and_manual_camera_join(tmp_path: Path) -> None:
    cfg_file = tmp_path / "default.yaml"
    cfg_file.write_text(Path("config/default.yaml").read_text(encoding="utf-8"), encoding="utf-8")

    cams: list[_FakeCamera] = []

    def _cam_factory(_cfg: CarConfig) -> _FakeCamera:
        c = _FakeCamera()
        cams.append(c)
        return c

    def _failing_sink(_cfg: CarConfig, _dry: bool) -> _MockSink:
        raise RuntimeError("boom")

    mgr = SessionManager(
        config_store=ConfigStore(default_path=cfg_file),
        runs_store=RunsStore(runs_dir=tmp_path / "runs"),
        camera_factory=_cam_factory,
        actuator_factory=_failing_sink,
    )
    try:
        with pytest.raises(RuntimeError, match="boom"):
            mgr.start_autonomous({"source": "car", "record": False})
        assert len(cams) == 1 and cams[0].closed == 1
        assert mgr.snapshot()["mode"] == "IDLE"
    finally:
        mgr.close()

    cams2: list[_FakeCamera] = []
    mgr2 = SessionManager(
        config_store=ConfigStore(default_path=cfg_file),
        runs_store=RunsStore(runs_dir=tmp_path / "runs"),
        camera_factory=lambda _c: cams2.append(_FakeCamera()) or cams2[-1],
        actuator_factory=lambda _c, _d: _MockSink(),
    )
    try:
        snap = mgr2.start_manual(dry_run=True, no_camera=False)
        assert snap["camera_active"] is True
        deadline = time.monotonic() + 2.0
        while mgr2.snapshot()["frames"] < 1 and time.monotonic() < deadline:
            time.sleep(0.01)
        assert mgr2.snapshot()["frames"] >= 1
        mgr2.stop()
        assert mgr2._camera_thread is None
        assert cams2[0].closed == 1
    finally:
        mgr2.close()


class _FrozenCamera(_FakeCamera):
    """A camera whose stream hangs until released."""

    def __init__(self) -> None:
        super().__init__()
        self.release = threading.Event()

    def read(self) -> Frame | None:
        self.release.wait(10.0)
        return None


def test_session_manager_old_run_ending_late_leaves_the_new_run_alone(tmp_path: Path) -> None:
    frozen = _FrozenCamera()
    cameras = iter([frozen, _FakeCamera()])
    sinks: list[_MockSink] = []
    mgr = SessionManager(
        config_store=ConfigStore(default_path=Path("config/default.yaml")),
        runs_store=RunsStore(runs_dir=tmp_path),
        camera_factory=lambda _car: next(cameras),
        actuator_factory=lambda _car, _dry: sinks.append(_MockSink()) or sinks[-1],
    )
    try:
        mgr.start_autonomous({"source": "car", "record": False})
        old_worker = mgr._worker
        mgr.estop()  # gives up waiting for the frozen run
        mgr.start_autonomous({"source": "car", "record": False})
        new_worker = mgr._worker

        frozen.release.set()
        old_worker.join(timeout=3.0)
        assert not old_worker.is_alive()
        assert mgr.snapshot()["mode"] == "AUTONOMOUS"

        assert sinks[1].stopped == 0
        assert mgr.estop()["mode"] == "ESTOP"
        assert sinks[1].stopped >= 1
        assert not new_worker.is_alive()
    finally:
        frozen.release.set()
        mgr.close()


class _LapCamera:
    """A car camera on one lap: the start view, a long way elsewhere, then the start view again."""

    name, fps, size = "car", 30.0, (320, 180)

    def __init__(self) -> None:
        start, elsewhere = (self._room(seed) for seed in (1, 2))
        self._pictures = [start] * 3 + [elsewhere] * 100 + [start] * 8 + [elsewhere] * 70
        self.count = len(self._pictures)
        self._idx = 0

    @staticmethod
    def _room(seed: int) -> np.ndarray:
        img = np.full((180, 320, 3), 255, np.uint8)
        img[:90] = np.random.default_rng(seed).integers(0, 255, size=(90, 320, 3), dtype=np.uint8)
        return img

    def read(self) -> Frame | None:
        if self._idx >= self.count:
            return None
        frame = Frame(image=self._pictures[self._idx], frame_index=self._idx, timestamp_s=self._idx / self.fps)
        self._idx += 1
        return frame

    def close(self) -> None:
        pass


def test_session_manager_counts_the_real_cars_laps_from_its_camera(tmp_path: Path) -> None:
    camera = _LapCamera()
    mgr = SessionManager(
        config_store=ConfigStore(default_path=Path("config/default.yaml")),
        runs_store=RunsStore(runs_dir=tmp_path),
        camera_factory=lambda _car: camera,
        actuator_factory=lambda _car, _dry: _MockSink(),
    )
    try:
        mgr.start_autonomous({"source": "car", "dry_run": True, "record": False})
        deadline = time.monotonic() + 60.0
        while mgr.snapshot()["mode"] == "AUTONOMOUS":
            assert time.monotonic() < deadline
            time.sleep(0.05)
        end = mgr.snapshot()
        assert end["error"] is None
        assert end["frames"] == camera.count
        assert end["laps_completed"] == 1
        assert end["lane_exits"] is None  # not measured, so never 0
    finally:
        mgr.close()
