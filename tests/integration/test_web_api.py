"""Flask test_client() API integration tests for 006-web-app."""

from __future__ import annotations

import io
import json
from pathlib import Path
import time

import cv2
import numpy as np
import pytest

from autonomous_rc_car.core_pipeline.config import CarConfig
from autonomous_rc_car.core_pipeline.contracts import DrivingCommand
from autonomous_rc_car.web_app.config_store import ConfigStore
from autonomous_rc_car.web_app.runs_store import RunsStore
from autonomous_rc_car.web_app.server import create_app
from autonomous_rc_car.web_app.session import SessionManager


class _FakeSink:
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


def _make_test_app(tmp_path: Path):
    cfg_file = tmp_path / "default.yaml"
    cfg_file.write_text(Path("config/default.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    sinks: list[_FakeSink] = []

    def _sink_factory(_cfg: CarConfig, _dry: bool) -> _FakeSink:
        s = _FakeSink()
        sinks.append(s)
        return s

    mgr = SessionManager(
        config_store=ConfigStore(default_path=cfg_file),
        runs_store=RunsStore(runs_dir=runs_dir),
        actuator_factory=_sink_factory,
        car_check_fn=lambda _c: (True, "OK: mock RTSP 200 OK"),
    )
    app = create_app(
        session_manager=mgr,
        runs_dir=runs_dir,
        uploads_dir=tmp_path / "uploads",
        config_path=cfg_file,
    )
    return app, mgr, sinks, cfg_file, runs_dir


def test_web_api_autonomous_estop_mode_lock_and_streaming(tmp_path: Path) -> None:
    app, mgr, _sinks, _cfg_file, _runs_dir = _make_test_app(tmp_path)
    client = app.test_client()
    try:
        r_idx = client.get("/")
        assert r_idx.status_code == 200 and b"E-STOP" in r_idx.data

        r_state = client.get("/api/state")
        assert r_state.status_code == 200
        assert r_state.get_json()["mode"] == "IDLE"

        r_opts = client.get("/api/options")
        assert r_opts.status_code == 200
        assert "oval" in r_opts.get_json()["tracks"]

        r_chk = client.post("/api/car/check")
        assert r_chk.status_code == 200 and r_chk.get_json()["ok"] is True

        # Start autonomous sim run
        r_start = client.post(
            "/api/autonomous/start",
            json={"source": "sim", "track": "oval", "record": False, "realtime": True, "max_duration_s": 4.0},
        )
        assert r_start.status_code == 200
        assert r_start.get_json()["mode"] == "AUTONOMOUS"

        # Mode lock & manual input strictly rejected (409)
        assert client.post("/api/manual/start", json={"no_camera": True}).status_code == 409
        assert client.post("/api/manual/input", json={"wheel": 20, "speed": 40}).status_code == 409
        assert client.post("/api/config/save").status_code == 409

        # MJPEG stream emits valid JPEG boundary & payload
        r_vid = client.get("/api/video.mjpg?max_frames=1")
        assert r_vid.status_code == 200
        assert "multipart/x-mixed-replace" in r_vid.content_type
        assert b"\xff\xd8" in r_vid.data

        # SSE stream emits JSON telemetry payload
        r_sse = client.get("/api/events?once=1")
        assert r_sse.status_code == 200
        assert b"data:" in r_sse.data

        # E-STOP halts active autonomous run immediately
        t0 = time.monotonic()
        r_estop = client.post("/api/estop")
        assert r_estop.status_code == 200
        assert r_estop.get_json()["mode"] == "ESTOP"
        assert time.monotonic() - t0 < 0.35
    finally:
        mgr.close()


def test_web_api_manual_config_save_and_runs_downloads(tmp_path: Path) -> None:
    app, mgr, sinks, cfg_file, runs_dir = _make_test_app(tmp_path)
    client = app.test_client()
    try:
        # Enter manual mode (no_camera=True)
        r_man = client.post("/api/manual/start", json={"dry_run": True, "no_camera": True})
        assert r_man.status_code == 200 and r_man.get_json()["mode"] == "MANUAL"

        r_in = client.post("/api/manual/input", json={"wheel": 15.0, "speed": 40.0, "reverse": False})
        assert r_in.status_code == 200 and r_in.get_json()["wheel"] == 15.0

        r_rel = client.post("/api/manual/input", json={"wheel": 50.0, "speed": 0.0, "reverse": False})
        assert r_rel.status_code == 200 and r_rel.get_json()["speed"] == 0.0

        r_trim = client.post("/api/manual/trim", json={"steer_trim": -14})
        assert r_trim.status_code == 200 and r_trim.get_json()["steer_trim"] == -14

        r_cap = client.post("/api/manual/speed-cap", json={"speed_cap_pct": 60.0})
        assert r_cap.status_code == 200 and r_cap.get_json()["manual_speed_cap"] == 60.0

        assert client.post("/api/stop").status_code == 200
        assert sinks[0].closed == 1

        # Config validation (400), session-only update, explicit Save & Reset
        assert client.post("/api/config", json={"car.steer_trim": 500}).status_code == 400
        assert client.post("/api/config", json={"control.max_speed": 62.0}).status_code == 200
        assert client.post("/api/config/save").status_code == 200
        assert "steer_trim: -14" in cfg_file.read_text(encoding="utf-8")
        assert client.post("/api/config/reset").status_code == 200

        # Runs browser + traversal protection
        sample_run = runs_dir / "sim_oval_demo"
        sample_run.mkdir()
        (sample_run / "meta.json").write_text(json.dumps({"source": "sim", "frames": 10}), encoding="utf-8")
        (sample_run / "log.csv").write_text("time,frame,wheel,speed\n0.0,0,50.0,40.0\n", encoding="utf-8")

        r_runs = client.get("/api/runs")
        assert r_runs.status_code == 200
        assert len(r_runs.get_json()["runs"]) == 1

        r_dl = client.get("/api/runs/sim_oval_demo/log.csv")
        assert r_dl.status_code == 200 and b"wheel,speed" in r_dl.data
        assert client.get("/api/runs/sim_oval_demo/not_allowed.txt").status_code == 400
        assert client.get("/api/runs/sim_oval_demo/overlay.mp4").status_code == 404
    finally:
        mgr.close()


def test_web_api_config_reset_syncs_manual_and_saves_toggles(tmp_path: Path) -> None:
    app, mgr, _sinks, cfg_file, _runs_dir = _make_test_app(tmp_path)
    client = app.test_client()
    try:
        r_idx = client.get("/")
        assert "no-store" in r_idx.headers.get("Cache-Control", "")
        html = r_idx.data.decode("utf-8")
        assert "cfgMinSpeed" in html
        assert "http://" not in html and "https://" not in html

        r_js = client.get("/static/app.js")
        assert r_js.status_code == 200
        assert "no-store" in r_js.headers.get("Cache-Control", "")
        js = r_js.data.decode("utf-8")
        assert "KeyW" in js
        assert "updateUI(snap)" in js

        # While in MANUAL, reset restores live trim & speed cap to YAML defaults
        assert client.post("/api/manual/start", json={"dry_run": True, "no_camera": True}).status_code == 200
        assert client.post("/api/manual/input", json={"wheel": 15.0, "speed": 40.0}).status_code == 200
        assert client.post("/api/manual/trim", json={"steer_trim": 10}).status_code == 200
        assert client.post("/api/manual/speed-cap", json={"speed_cap_pct": 85.0}).status_code == 200

        r_reset = client.post("/api/config/reset")
        assert r_reset.status_code == 200
        state = client.get("/api/state").get_json()
        assert state["steer_trim"] == -21
        assert state["manual_speed_cap"] == 40.0
        r_stop = client.post("/api/stop")
        assert r_stop.status_code == 200 and r_stop.get_json()["mode"] == "IDLE"
        assert client.post("/api/manual/start", json={"dry_run": True, "no_camera": True}).status_code == 200
        assert client.post("/api/stop").get_json()["mode"] == "IDLE"

        # Updating min_speed + toggles and saving persists all of them atomically
        r_upd = client.post(
            "/api/config",
            json={
                "control.min_speed": 25.0,
                "perception.debug_overlay": True,
                "run.record": False,
            },
        )
        assert r_upd.status_code == 200
        assert client.post("/api/config/save").status_code == 200
        saved_text = cfg_file.read_text(encoding="utf-8")
        assert "min_speed: 25.0" in saved_text
        assert "debug_overlay: true" in saved_text
        assert "record: false" in saved_text
    finally:
        mgr.close()


def _build_synthetic_mp4_bytes(tmp_path: Path, n_frames: int = 4) -> bytes:
    vid = tmp_path / "synth.mp4"
    writer = cv2.VideoWriter(str(vid), cv2.VideoWriter_fourcc(*"mp4v"), 15.0, (160, 90))
    assert writer.isOpened()
    for i in range(n_frames):
        frame = np.full((90, 160, 3), 220, dtype=np.uint8)
        cv2.line(frame, (80, 40), (80, 89), (30, 30, 30), 6)
        frame[0, 0, 0] = i % 255
        writer.write(frame)
    writer.release()
    return vid.read_bytes()


def test_web_api_video_upload_and_no_data_videos_required(tmp_path: Path) -> None:
    app, mgr, _sinks, cfg_file, runs_dir = _make_test_app(tmp_path)
    # Even if default.yaml still points to a missing data/videos/4.mp4, nothing returns 500
    legacy_text = cfg_file.read_text(encoding="utf-8")
    legacy_text = legacy_text.replace('source: "sim"', 'source: "video"', 1).replace(
        "video_path: null", 'video_path: "data/videos/4.mp4"', 1
    )
    cfg_file.write_text(legacy_text, encoding="utf-8")

    client = app.test_client()
    try:
        html = client.get("/").data.decode("utf-8")
        assert "autoVideoFile" in html
        assert "btnPickVideo" in html
        assert "autoVideo\"" not in html

        assert client.get("/api/state").status_code == 200
        opts = client.get("/api/options")
        assert opts.status_code == 200
        assert opts.get_json()["videos"] == []
        assert client.get("/api/events?once=1").status_code == 200
        assert client.post("/api/config", json={"control.max_speed": 70.0}).status_code == 200
        assert client.post("/api/manual/start", json={"dry_run": True, "no_camera": True}).status_code == 200
        assert client.post("/api/stop").status_code == 200
        assert client.post("/api/estop").status_code == 200

        # Missing video_path for source="video" fails cleanly with 400 (not 500)
        r_no_vid = client.post("/api/autonomous/start", json={"source": "video"})
        assert r_no_vid.status_code == 400

        # Upload validation errors (missing file, bad extension, corrupt video bytes)
        assert client.post("/api/videos/upload").status_code == 400
        assert (
            client.post(
                "/api/videos/upload",
                data={"file": (io.BytesIO(b"hello"), "notes.txt")},
                content_type="multipart/form-data",
            ).status_code
            == 400
        )
        assert (
            client.post(
                "/api/videos/upload",
                data={"file": (io.BytesIO(b"not a real mp4"), "bad.mp4")},
                content_type="multipart/form-data",
            ).status_code
            == 400
        )

        # Valid video upload + autonomous run using uploaded path
        mp4_bytes = _build_synthetic_mp4_bytes(tmp_path, n_frames=5)
        r_up = client.post(
            "/api/videos/upload",
            data={"file": (io.BytesIO(mp4_bytes), "my track.mp4")},
            content_type="multipart/form-data",
        )
        assert r_up.status_code == 200
        up_json = r_up.get_json()
        assert up_json["filename"] == "my track.mp4"
        assert up_json["frames"] >= 1
        assert Path(up_json["video_path"]).is_file()

        r_start = client.post(
            "/api/autonomous/start",
            json={
                "source": "video",
                "video_path": up_json["video_path"],
                "record": False,
                "realtime": False,
            },
        )
        assert r_start.status_code == 200
        deadline = time.monotonic() + 3.0
        while client.get("/api/state").get_json()["mode"] != "IDLE" and time.monotonic() < deadline:
            time.sleep(0.02)
        assert client.get("/api/state").get_json()["mode"] == "IDLE"

        # _uploads directory is never listed in /api/runs
        assert client.get("/api/runs").get_json()["runs"] == []
    finally:
        mgr.close()
