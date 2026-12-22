"""Flask HTTP, SSE telemetry, and MJPEG live-video server for 006-web-app."""

from __future__ import annotations

import atexit
import json
from pathlib import Path
import queue
import re
import signal
from typing import Any
import uuid

import cv2
from flask import Flask, Response, jsonify, request, send_file, send_from_directory

from autonomous_rc_car.core_pipeline.config import ALLOWED_SIM_TRACKS, ConfigError
from autonomous_rc_car.web_app.config_store import ConfigStore
from autonomous_rc_car.web_app.runs_store import RunsStore
from autonomous_rc_car.web_app.session import SessionConflictError, SessionManager

_STATIC_DIR = Path(__file__).resolve().parent / "static"
ALLOWED_VIDEO_EXTENSIONS = frozenset({".mp4", ".avi", ".mov", ".mkv", ".m4v", ".webm"})


def create_app(
    session_manager: SessionManager | None = None,
    *,
    runs_dir: Path | str = Path("runs"),
    videos_dir: Path | str | None = None,
    uploads_dir: Path | str | None = None,
    config_path: Path | str = Path("config/default.yaml"),
) -> Flask:
    """Create and configure the Flask web application."""
    mgr = session_manager or SessionManager(
        config_store=ConfigStore(default_path=Path(config_path)),
        runs_store=RunsStore(runs_dir=Path(runs_dir)),
    )
    _ = videos_dir  # Kept optional for backwards-compatible callers; data/videos is not required.
    uploads_root = Path(uploads_dir) if uploads_dir is not None else (Path(runs_dir) / "_uploads")

    app = Flask(__name__, static_folder=str(_STATIC_DIR), static_url_path="/static")
    app.config["SESSION_MANAGER"] = mgr

    @app.errorhandler(ConfigError)
    def _handle_config_error(exc: ConfigError) -> tuple[Response, int]:
        return jsonify({"error": str(exc)}), 400

    @app.after_request
    def _no_cache_static(response: Response) -> Response:
        if request.path == "/" or request.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
        return response

    def _json_body() -> dict[str, Any]:
        data = request.get_json(silent=True)
        if data is None:
            return {}
        if not isinstance(data, dict):
            raise ValueError("JSON request body must be an object")
        return data

    @app.get("/")
    def index() -> Response:
        return send_from_directory(_STATIC_DIR, "index.html")

    @app.get("/api/state")
    def api_state() -> Response:
        return jsonify(mgr.snapshot())

    @app.get("/api/events")
    def api_events() -> Response:
        once = request.args.get("once") == "1"
        sub = mgr.subscribe_events()

        def _gen():
            try:
                while True:
                    try:
                        snap = sub.get(timeout=1.0)
                    except queue.Empty:
                        snap = mgr.snapshot()
                    yield f"data: {json.dumps(snap)}\n\n"
                    if once:
                        break
            finally:
                mgr.unsubscribe_events(sub)

        return Response(_gen(), mimetype="text/event-stream", headers={"Cache-Control": "no-cache"})

    @app.get("/api/video.mjpg")
    def api_video_mjpg() -> Response:
        max_frames_raw = request.args.get("max_frames")
        max_frames = int(max_frames_raw) if (max_frames_raw and max_frames_raw.isdigit()) else None
        return Response(
            mgr.broadcaster.mjpeg_stream(max_frames=max_frames),
            mimetype="multipart/x-mixed-replace; boundary=frame",
            headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
        )

    @app.get("/api/options")
    def api_options() -> Response:
        return jsonify(
            {
                "videos": [],
                "tracks": list(ALLOWED_SIM_TRACKS),
                "config": mgr.config_store.get_tunable_dict(),
            }
        )

    @app.post("/api/videos/upload")
    def api_videos_upload() -> tuple[Response, int] | Response:
        uploaded = request.files.get("file")
        if uploaded is None or not uploaded.filename:
            return jsonify({"error": "No video file selected."}), 400

        safe_name = Path(uploaded.filename.replace("\\", "/")).name
        ext = Path(safe_name).suffix.lower()
        if ext not in ALLOWED_VIDEO_EXTENSIONS:
            allowed = ", ".join(sorted(ALLOWED_VIDEO_EXTENSIONS))
            return jsonify({"error": f"Unsupported video format {ext!r}. Allowed: {allowed}"}), 400

        clean_name = re.sub(r"[^A-Za-z0-9._-]", "_", safe_name)
        uploads_root.mkdir(parents=True, exist_ok=True)
        dest = uploads_root / f"{uuid.uuid4().hex[:8]}_{clean_name}"
        uploaded.save(dest)

        cap = cv2.VideoCapture(str(dest))
        try:
            ok_frame = False
            fps = 0.0
            frame_count = 0
            if cap.isOpened():
                ok_frame, _ = cap.read()
                fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
                frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        finally:
            cap.release()

        if not ok_frame:
            dest.unlink(missing_ok=True)
            return jsonify({"error": "Selected file is not a readable video."}), 400

        if mgr.snapshot().get("mode") != "AUTONOMOUS":
            try:
                existing = sorted(
                    (p for p in uploads_root.iterdir() if p.is_file()),
                    key=lambda p: p.stat().st_mtime,
                    reverse=True,
                )
                for old in existing[5:]:
                    old.unlink(missing_ok=True)
            except OSError:
                pass

        return jsonify(
            {
                "video_path": str(dest),
                "filename": safe_name,
                "size_bytes": dest.stat().st_size,
                "fps": round(fps, 2) if fps > 0 else 0.0,
                "frames": max(0, frame_count),
            }
        )

    @app.post("/api/car/check")
    def api_car_check() -> Response:
        ok, message = mgr.check_car()
        return jsonify({"ok": ok, "message": message})

    @app.post("/api/autonomous/start")
    def api_autonomous_start() -> tuple[Response, int] | Response:
        try:
            snap = mgr.start_autonomous(_json_body())
            return jsonify(snap)
        except SessionConflictError as exc:
            return jsonify({"error": str(exc)}), 409
        except (ConfigError, FileNotFoundError, ValueError) as exc:
            return jsonify({"error": str(exc)}), 400
        except RuntimeError as exc:
            return jsonify({"error": str(exc)}), 502

    @app.post("/api/manual/start")
    def api_manual_start() -> tuple[Response, int] | Response:
        try:
            body = _json_body()
            snap = mgr.start_manual(
                dry_run=bool(body.get("dry_run", False)),
                no_camera=bool(body.get("no_camera", False)),
            )
            return jsonify(snap)
        except SessionConflictError as exc:
            return jsonify({"error": str(exc)}), 409
        except (ConfigError, ValueError) as exc:
            return jsonify({"error": str(exc)}), 400
        except RuntimeError as exc:
            return jsonify({"error": str(exc)}), 502

    @app.post("/api/manual/input")
    def api_manual_input() -> tuple[Response, int] | Response:
        try:
            body = _json_body()
            snap = mgr.send_manual_input(
                wheel=body.get("wheel", 50.0),
                speed=body.get("speed", 0.0),
                reverse=bool(body.get("reverse", False)),
            )
            return jsonify(snap)
        except SessionConflictError as exc:
            return jsonify({"error": str(exc)}), 409
        except (TypeError, ValueError) as exc:
            return jsonify({"error": str(exc)}), 400

    @app.post("/api/manual/trim")
    def api_manual_trim() -> tuple[Response, int] | Response:
        try:
            body = _json_body()
            raw_trim = body.get("steer_trim")
            if isinstance(raw_trim, bool) or not isinstance(raw_trim, int):
                raise ValueError("steer_trim must be an integer")
            snap = mgr.set_manual_trim(raw_trim)
            return jsonify(snap)
        except SessionConflictError as exc:
            return jsonify({"error": str(exc)}), 409
        except (ConfigError, ValueError) as exc:
            return jsonify({"error": str(exc)}), 400

    @app.post("/api/manual/speed-cap")
    def api_manual_speed_cap() -> tuple[Response, int] | Response:
        try:
            body = _json_body()
            snap = mgr.set_manual_speed_cap(body.get("speed_cap_pct", 40.0))
            return jsonify(snap)
        except SessionConflictError as exc:
            return jsonify({"error": str(exc)}), 409
        except (ConfigError, TypeError, ValueError) as exc:
            return jsonify({"error": str(exc)}), 400

    @app.post("/api/stop")
    def api_stop() -> Response:
        return jsonify(mgr.stop())

    @app.post("/api/estop")
    def api_estop() -> Response:
        return jsonify(mgr.estop())

    @app.post("/api/config")
    def api_config_update() -> tuple[Response, int] | Response:
        try:
            return jsonify(mgr.update_config(_json_body()))
        except SessionConflictError as exc:
            return jsonify({"error": str(exc)}), 409
        except (ConfigError, ValueError) as exc:
            return jsonify({"error": str(exc)}), 400

    @app.post("/api/config/save")
    def api_config_save() -> tuple[Response, int] | Response:
        try:
            path, cfg_dict = mgr.save_config()
            return jsonify({"saved": str(path), "config": cfg_dict})
        except SessionConflictError as exc:
            return jsonify({"error": str(exc)}), 409
        except (ConfigError, OSError, ValueError) as exc:
            return jsonify({"error": str(exc)}), 400

    @app.post("/api/config/reset")
    def api_config_reset() -> tuple[Response, int] | Response:
        try:
            return jsonify(mgr.reset_config())
        except SessionConflictError as exc:
            return jsonify({"error": str(exc)}), 409

    @app.get("/api/runs")
    def api_runs_list() -> Response:
        return jsonify({"runs": mgr.runs_store.list_runs()})

    @app.get("/api/runs/<run_id>/<filename>")
    def api_runs_download(run_id: str, filename: str) -> tuple[Response, int] | Response:
        try:
            path = mgr.runs_store.resolve_artifact(run_id, filename)
            return send_file(path, as_attachment=True, download_name=filename)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except FileNotFoundError as exc:
            return jsonify({"error": str(exc)}), 404

    return app


def run_web_server(host: str = "0.0.0.0", port: int = 8000) -> int:
    """Start the Flask web server with clean hardware shutdown on exit."""
    mgr = SessionManager()
    app = create_app(session_manager=mgr)

    atexit.register(mgr.close)

    def _handle_sig(_signum: int, _frame: object) -> None:
        mgr.close()
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, _handle_sig)

    print(
        f"Autonomous RC-Car Web App running at http://{host}:{port}\n"
        f"  Laptop:     http://localhost:{port}\n"
        f"  Smartphone: http://<your-mac-ip>:{port} (same Wi-Fi)"
    )
    try:
        app.run(host=host, port=port, threaded=True, use_reloader=False)
    except KeyboardInterrupt:
        pass
    finally:
        mgr.close()
    return 0
