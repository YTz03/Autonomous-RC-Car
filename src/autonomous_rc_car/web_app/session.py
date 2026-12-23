"""Single-session autonomous/manual coordinator with mode locking and E-STOP."""

from __future__ import annotations

import math
from pathlib import Path
import queue
import threading
import time
from typing import Any, Callable

from autonomous_rc_car.car_bridge.actuator import RCCarActuator
from autonomous_rc_car.car_bridge.camera import CarCameraSource, check_car_connection
from autonomous_rc_car.car_bridge.manual import ManualDriveSession
from autonomous_rc_car.core_pipeline.config import CarConfig, ConfigError, ALLOWED_SIM_TRACKS
from autonomous_rc_car.core_pipeline.contracts import (
    NEUTRAL_STOP,
    CommandSink,
    DrivingCommand,
    Frame,
    FrameSource,
    LanePerceptionResult,
    NullCommandSink,
)
from autonomous_rc_car.core_pipeline.pipeline import Pipeline
from autonomous_rc_car.core_pipeline.recorder import RunRecorder, make_unique_run_dir
from autonomous_rc_car.core_pipeline.sources import VideoFileSource
from autonomous_rc_car.driving_controller import DrivingController, vehicle_for
from autonomous_rc_car.fpv_simulator import RoomTrackSimulator, make_simulator
from autonomous_rc_car.lane_perception import detector_for
from autonomous_rc_car.lane_perception.overlay import LaneOverlayRenderer
from autonomous_rc_car.lap_counter import LapCounter
from autonomous_rc_car.web_app.broadcaster import FrameBroadcaster
from autonomous_rc_car.web_app.config_store import ConfigStore
from autonomous_rc_car.web_app.runs_store import RunsStore


class SessionConflictError(RuntimeError):
    """Raised on locked mode transitions or manual inputs during AUTONOMOUS."""


class SessionManager:
    """Thread-safe controller for IDLE / AUTONOMOUS / MANUAL / ESTOP web sessions."""

    def __init__(
        self,
        config_store: ConfigStore | None = None,
        broadcaster: FrameBroadcaster | None = None,
        runs_store: RunsStore | None = None,
        map_broadcaster: FrameBroadcaster | None = None,
        actuator_factory: Callable[[CarConfig, bool], CommandSink] | None = None,
        camera_factory: Callable[[CarConfig, float], FrameSource] | None = None,
        car_check_fn: Callable[[CarConfig], tuple[bool, str]] | None = None,
    ) -> None:
        self.config_store = config_store or ConfigStore()
        self.broadcaster = broadcaster or FrameBroadcaster()
        self.runs_store = runs_store or RunsStore()
        # the simulator's view from above, shown beside the car's picture
        self.map_broadcaster = map_broadcaster or FrameBroadcaster()
        self._actuator_factory = actuator_factory or (
            lambda car_cfg, dry_run: RCCarActuator(car_cfg, dry_run=dry_run)
        )
        self._camera_factory = camera_factory or (
            lambda car_cfg, fps: CarCameraSource(car_cfg, default_fps=fps)
        )
        self._car_check_fn = car_check_fn or check_car_connection

        self._lock = threading.RLock()
        self._mode = "IDLE"
        self._source: str | None = None
        self._track: str | None = None  # simulator only
        self._healthy_car: bool | None = None  # simulator only
        self._dry_run = False
        self._camera_active = False
        self._error: str | None = None
        self._run_dir: str | None = None

        self._frames = 0
        self._fps = 0.0
        self._skipped = 0  # simulator pictures passed over to keep real time
        self._wheel = 50.0
        self._speed = 0.0
        self._command_state = "IDLE"
        self._confidence = 0.0
        self._start_wall = 0.0
        self._elapsed_s = 0.0
        self._laps_completed = 0
        self._lane_exits = 0

        self._worker: threading.Thread | None = None
        self._camera_thread: threading.Thread | None = None
        self._stop_event: threading.Event | None = None
        self._active_sink: CommandSink | None = None
        self._manual_session: ManualDriveSession | None = None

        self._subs_lock = threading.Lock()
        self._subscribers: list[queue.Queue[dict[str, Any]]] = []
        self._last_emit_t = 0.0

    def snapshot(self) -> dict[str, Any]:
        """Return current TelemetrySnapshot dictionary."""
        cfg = self.config_store.load_effective()
        with self._lock:
            elapsed = (
                max(0.0, time.monotonic() - self._start_wall)
                if self._mode in {"AUTONOMOUS", "MANUAL"} and self._start_wall > 0.0
                else self._elapsed_s
            )
            trim = (
                self._manual_session.steer_trim
                if self._manual_session is not None
                else int(cfg.car.steer_trim)
            )
            cap = (
                self._manual_session.speed_cap_pct
                if self._manual_session is not None
                else float(cfg.car.manual_speed_pct)
            )
            return {
                "mode": self._mode,
                "source": self._source,
                "track": self._track,
                "healthy_car": self._healthy_car,
                "frames": self._frames,
                "fps": round(self._fps, 1),
                "skipped": self._skipped,
                "wheel": round(self._wheel, 1),
                "speed": round(self._speed, 1),
                "command_state": self._command_state,
                "confidence": round(self._confidence, 3),
                "elapsed_s": round(elapsed, 2),
                "laps_completed": self._laps_completed,
                "lane_exits": self._lane_exits,
                "steer_trim": trim,
                "manual_speed_cap": round(cap, 1),
                "camera_active": self._camera_active,
                "dry_run": self._dry_run,
                "run_dir": self._run_dir,
                "error": self._error,
            }

    def subscribe_events(self) -> queue.Queue[dict[str, Any]]:
        q: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=16)
        with self._subs_lock:
            self._subscribers.append(q)
        q.put_nowait(self.snapshot())
        return q

    def unsubscribe_events(self, q: queue.Queue[dict[str, Any]]) -> None:
        with self._subs_lock:
            self._subscribers = [sub for sub in self._subscribers if sub is not q]

    def _emit_snapshot(self, *, force: bool = False) -> None:
        now = time.monotonic()
        if not force and (now - self._last_emit_t) < 0.095:
            return
        self._last_emit_t = now
        snap = self.snapshot()
        with self._subs_lock:
            subs = list(self._subscribers)
        for q in subs:
            if q.full():
                try:
                    q.get_nowait()
                except queue.Empty:
                    pass
            try:
                q.put_nowait(snap)
            except queue.Full:
                pass

    def check_car(self) -> tuple[bool, str]:
        """Check physical RC car connectivity using current effective CarConfig."""
        cfg = self.config_store.load_effective()
        return self._car_check_fn(cfg.car)

    def start_autonomous(self, req: dict[str, Any] | None = None) -> dict[str, Any]:
        """Validate RunLaunchRequest and start an autonomous Pipeline run in background."""
        payload = req or {}
        if not isinstance(payload, dict):
            raise ValueError("Request body must be a JSON object")

        source_name = str(payload.get("source") or "sim")
        if source_name not in {"video", "sim", "car"}:
            raise ValueError(f"Invalid source: {source_name!r}")

        track = str(payload.get("track") or "white")
        if track not in ALLOWED_SIM_TRACKS:
            raise ValueError(f"Invalid track: {track!r}")

        healthy_car = payload.get("healthy_car")

        dry_run = bool(payload.get("dry_run", False))
        realtime = bool(payload.get("realtime", True))
        video_path = payload.get("video_path")
        if video_path is not None:
            video_path = str(video_path)
        record_override = payload.get("record")
        if record_override is not None:
            record_override = bool(record_override)
        debug_override = payload.get("debug_overlay")
        if debug_override is not None:
            debug_override = bool(debug_override)
        max_dur_raw = payload.get("max_duration_s")
        max_dur: float | None = None
        if max_dur_raw is not None:
            max_dur = float(max_dur_raw)
            if not (math.isfinite(max_dur) and max_dur > 0.0):
                raise ValueError("max_duration_s must be > 0")

        with self._lock:
            if self._mode in {"AUTONOMOUS", "MANUAL"}:
                raise SessionConflictError(
                    f"Cannot start Autonomous Mode while {self._mode} is active. Stop or E-STOP first."
                )

            cli_ov: dict[str, Any] = {
                "source": source_name,
                "runs_dir": str(self.runs_store.runs_dir),
            }
            if video_path is not None:
                cli_ov["video_path"] = video_path
            if record_override is not None:
                cli_ov["record"] = record_override
            if max_dur is not None:
                cli_ov["max_duration_s"] = max_dur
            if source_name == "video":
                cli_ov["realtime"] = False  # Pipeline paces uniformly via realtime_fps

            perc_ov = {"debug_overlay": debug_override} if debug_override is not None else None
            sim_ov = self._sim_overrides(track, healthy_car) if source_name == "sim" else None

            cfg = self.config_store.load_effective(
                cli_overrides=cli_ov,
                perception_overrides=perc_ov,
                sim_overrides=sim_ov,
            )

            sim_instance: RoomTrackSimulator | None = None
            # real car: count laps from the camera picture (start line and start view)
            lap_counter: LapCounter | None = LapCounter() if source_name == "car" else None
            source: FrameSource | None = None
            sink: CommandSink | None = None
            recorder: RunRecorder | None = None
            run_dir_str: str | None = None
            try:
                if source_name == "sim":
                    sim_instance = make_simulator(cfg.sim, cfg.car, draw_ahead=realtime)
                    source = sim_instance
                    sink = sim_instance
                    effective_max_dur = max_dur if max_dur is not None else cfg.sim.max_duration_s
                elif source_name == "car":
                    source = self._camera_factory(cfg.car, cfg.run.default_fps)
                    sink = self._actuator_factory(cfg.car, dry_run)
                    effective_max_dur = cfg.run.max_duration_s
                else:
                    source = VideoFileSource(
                        path=cfg.run.video_path,
                        realtime=False,
                        default_fps=cfg.run.default_fps,
                    )
                    sink = NullCommandSink()
                    effective_max_dur = cfg.run.max_duration_s

                if cfg.run.record:
                    label = f"{source.name}_{cfg.sim.track}" if sim_instance is not None else source.name
                    run_dir = make_unique_run_dir(cfg.run.runs_dir, label)
                    run_dir_str = str(run_dir)
                    recorder = RunRecorder(
                        run_dir=run_dir,
                        fps=source.fps,
                        size=source.size,
                        config_snapshot=cfg.to_dict(),
                        extra_meta_provider=(
                            (lambda: {"race_telemetry": sim_instance.telemetry().to_dict()})
                            if sim_instance is not None
                            else (
                                (lambda: {"lap_telemetry": lap_counter.telemetry.to_dict()})
                                if lap_counter is not None
                                else None
                            )
                        ),
                        topdown_provider=(
                            sim_instance.render_topdown if sim_instance is not None else None
                        ),
                    )
            except Exception:
                if sink is not None and sink is not source:
                    try:
                        sink.close()
                    except Exception:
                        pass
                if source is not None:
                    try:
                        source.close()
                    except Exception:
                        pass
                raise

            stop_event = threading.Event()
            self._stop_event = stop_event
            self._active_sink = sink
            self._mode = "AUTONOMOUS"
            self._source = source_name
            self._track = cfg.sim.track if sim_instance is not None else None
            self._healthy_car = cfg.sim.healthy_car if sim_instance is not None else None
            self._dry_run = dry_run
            self._camera_active = True
            self._error = None
            self._run_dir = run_dir_str
            self._skipped = 0
            self._frames = 0
            self._fps = 0.0
            self._wheel = 50.0
            self._speed = 0.0
            self._command_state = "IDLE"
            self._confidence = 0.0
            self._start_wall = time.monotonic()
            self._elapsed_s = 0.0
            self._laps_completed = 0
            self._lane_exits = 0

            def _on_frame(
                vis: Any,
                frame: Frame,
                res: LanePerceptionResult,
                cmd: DrivingCommand,
            ) -> None:
                self.broadcaster.publish_bgr(vis)
                if sim_instance is not None:
                    self.map_broadcaster.publish_bgr(sim_instance.render_topdown())
                if lap_counter is not None:
                    lap_counter.update(frame.image, cmd.speed, frame.timestamp_s)
                now_t = time.monotonic()
                with self._lock:
                    self._frames += 1
                    elapsed_t = max(1e-6, now_t - self._start_wall)
                    self._fps = self._frames / elapsed_t
                    self._wheel = cmd.wheel
                    self._speed = cmd.speed
                    self._command_state = cmd.state
                    self._confidence = float(res.confidence)
                    self._elapsed_s = elapsed_t
                    if sim_instance is not None:
                        tel = sim_instance.telemetry()
                        self._skipped = sim_instance.skipped
                        self._laps_completed = tel.laps_completed
                        self._lane_exits = tel.lane_exits
                    elif lap_counter is not None:
                        self._laps_completed = lap_counter.laps
                self._emit_snapshot(force=False)

            pace_fps = source.fps if (realtime and source_name in {"video", "sim"}) else None
            # a copy of a real track is seen and driven like the real car
            world = getattr(sim_instance, "detector_source", source_name)
            pipeline = Pipeline(
                source=source,
                sink=sink,
                perception=detector_for(world, cfg.perception, cfg.sim),
                control=DrivingController(cfg.control, vehicle_for(world, cfg)),
                overlay=LaneOverlayRenderer(debug_overlay=cfg.perception.debug_overlay, source=source.name),
                recorder=recorder,
                max_duration_s=effective_max_dur,
                default_fps=cfg.run.default_fps,
                frame_callback=_on_frame,
                realtime_fps=pace_fps,
            )

            def _worker() -> None:
                err_msg: str | None = None
                try:
                    pipeline.run(stop_event=stop_event)
                except Exception as exc:
                    err_msg = str(exc)
                finally:
                    if lap_counter is not None:
                        lap_counter.close()
                    try:
                        sink.close()
                    finally:
                        source.close()
                    with self._lock:
                        if self._mode != "ESTOP":
                            self._mode = "IDLE"
                        self._camera_active = False
                        self._active_sink = None
                        self._stop_event = None
                        self._elapsed_s = max(0.0, time.monotonic() - self._start_wall)
                        self._wheel = 50.0
                        self._speed = 0.0
                        self._command_state = "ESTOP" if self._mode == "ESTOP" else "IDLE"
                        if err_msg:
                            self._error = err_msg
                    self._emit_snapshot(force=True)

            self._worker = threading.Thread(target=_worker, name="web-autonomous", daemon=True)
            self._worker.start()

        self._emit_snapshot(force=True)
        return self.snapshot()

    @staticmethod
    def _sim_overrides(track: str, healthy_car: Any) -> dict[str, Any]:
        overrides: dict[str, Any] = {"track": track}
        if healthy_car is not None:
            overrides["healthy_car"] = bool(healthy_car)
        return overrides

    def start_manual(self, *, dry_run: bool = False, no_camera: bool = False) -> dict[str, Any]:
        """Enter Manual Mode backed by 005 ManualDriveSession and 50 ms disconnect watchdog."""
        with self._lock:
            if self._mode in {"AUTONOMOUS", "MANUAL"}:
                raise SessionConflictError(
                    f"Cannot enter Manual Mode while {self._mode} is active. Stop or E-STOP first."
                )

            cfg = self.config_store.load_effective()
            actuator = self._actuator_factory(cfg.car, bool(dry_run))
            session = ManualDriveSession(cfg.car, actuator)

            camera: FrameSource | None = None
            cam_err: str | None = None
            if not no_camera:
                try:
                    camera = self._camera_factory(cfg.car, cfg.run.default_fps)
                except Exception as exc:
                    cam_err = f"Camera unavailable ({exc}); running control-only manual mode."

            stop_event = threading.Event()
            self._stop_event = stop_event
            self._active_sink = actuator
            self._manual_session = session
            self._mode = "MANUAL"
            self._source = "car"
            self._track = self._healthy_car = None
            self._dry_run = bool(dry_run)
            self._camera_active = camera is not None
            self._error = cam_err
            self._run_dir = None
            self._frames = 0
            self._fps = 0.0
            self._wheel = 50.0
            self._speed = 0.0
            self._command_state = "IDLE"
            self._confidence = 0.0
            self._start_wall = time.monotonic()
            self._elapsed_s = 0.0
            self._laps_completed = 0
            self._lane_exits = 0

            def _manual_loop() -> None:
                try:
                    while not stop_event.wait(0.05):
                        with self._lock:
                            if stop_event.is_set() or self._manual_session is None:
                                break
                            cmd = session.tick()
                            self._wheel = cmd.wheel
                            self._speed = cmd.speed
                            self._command_state = cmd.state
                            self._elapsed_s = max(0.0, time.monotonic() - self._start_wall)
                        self._emit_snapshot(force=False)
                finally:
                    try:
                        session.close()
                    finally:
                        if camera is not None:
                            camera.close()

            def _camera_loop() -> None:
                if camera is None:
                    return
                detector = detector_for("car", cfg.perception)
                overlay = LaneOverlayRenderer(debug_overlay=cfg.perception.debug_overlay, source="car")
                while not stop_event.is_set():
                    frame = camera.read()
                    if frame is None:
                        with self._lock:
                            self._camera_active = False
                        break
                    cmd = session.current_command()
                    res = detector.process(frame)
                    vis = overlay.render(frame, res, cmd)
                    self.broadcaster.publish_bgr(vis)
                    with self._lock:
                        self._frames += 1
                        self._elapsed_s = max(1e-6, time.monotonic() - self._start_wall)
                        self._fps = self._frames / self._elapsed_s
                        self._confidence = float(res.confidence)

            if camera is not None:
                self._camera_thread = threading.Thread(
                    target=_camera_loop, name="web-manual-cam", daemon=True
                )
                self._camera_thread.start()
            else:
                self._camera_thread = None

            self._worker = threading.Thread(target=_manual_loop, name="web-manual", daemon=True)
            self._worker.start()

        self._emit_snapshot(force=True)
        return self.snapshot()

    def send_manual_input(
        self, wheel: float, speed: float, *, reverse: bool = False
    ) -> dict[str, Any]:
        """Apply immediate manual wheel/speed/reverse command via ManualDriveSession."""
        w = float(wheel)
        s = float(speed)
        if not (math.isfinite(w) and math.isfinite(s)):
            raise ValueError("wheel and speed must be finite numbers")

        with self._lock:
            if self._mode != "MANUAL" or self._manual_session is None:
                raise SessionConflictError(
                    f"Manual input rejected: active mode is {self._mode} (must be MANUAL)."
                )
            cmd = self._manual_session.set_command(w, s, reverse=bool(reverse))
            self._wheel = cmd.wheel
            self._speed = cmd.speed
            self._command_state = cmd.state
        self._emit_snapshot(force=True)
        return self.snapshot()

    def set_manual_trim(self, steer_trim: int) -> dict[str, Any]:
        """Update session steer_trim and transmit live if in MANUAL mode."""
        if isinstance(steer_trim, bool) or not isinstance(steer_trim, int):
            raise ValueError("steer_trim must be an integer")
        if steer_trim < -64 or steer_trim > 64:
            raise ValueError("steer_trim must be in [-64, 64]")

        with self._lock:
            if self._mode == "AUTONOMOUS":
                raise SessionConflictError("Cannot adjust steer_trim while AUTONOMOUS is active.")
            self.config_store.update_session({"car.steer_trim": steer_trim})
            if self._mode == "MANUAL" and self._manual_session is not None:
                self._manual_session.set_trim(steer_trim)
        self._emit_snapshot(force=True)
        return self.snapshot()

    def set_manual_speed_cap(self, speed_cap_pct: float) -> dict[str, Any]:
        """Update session manual speed cap and apply live if in MANUAL mode."""
        cap = float(speed_cap_pct)
        if not math.isfinite(cap) or cap < 5.0 or cap > 100.0:
            raise ValueError("speed_cap_pct must be in [5.0, 100.0]")

        with self._lock:
            if self._mode == "AUTONOMOUS":
                raise SessionConflictError("Cannot adjust speed cap while AUTONOMOUS is active.")
            self.config_store.update_session({"car.manual_speed_pct": cap})
            if self._mode == "MANUAL" and self._manual_session is not None:
                self._manual_session.set_speed_cap(cap)
        self._emit_snapshot(force=True)
        return self.snapshot()

    def update_config(self, updates: dict[str, Any]) -> dict[str, Any]:
        """Validate and apply session-only config updates (blocked while AUTONOMOUS)."""
        with self._lock:
            if self._mode == "AUTONOMOUS":
                raise SessionConflictError("Cannot edit config while AUTONOMOUS is active.")
            cfg = self.config_store.update_session(updates)
            if self._mode == "MANUAL" and self._manual_session is not None:
                if self._manual_session.steer_trim != cfg.car.steer_trim:
                    self._manual_session.set_trim(cfg.car.steer_trim)
                if self._manual_session.speed_cap_pct != cfg.car.manual_speed_pct:
                    self._manual_session.set_speed_cap(cfg.car.manual_speed_pct)
            tunable = self.config_store.get_tunable_dict()
        self._emit_snapshot(force=True)
        return tunable

    def save_config(self) -> tuple[Path, dict[str, Any]]:
        """Atomically persist validated session config to YAML (blocked while AUTONOMOUS)."""
        with self._lock:
            if self._mode == "AUTONOMOUS":
                raise SessionConflictError("Cannot save config while AUTONOMOUS is active.")
            path = self.config_store.save_to_yaml()
            tunable = self.config_store.get_tunable_dict()
        return path, tunable

    def reset_config(self) -> dict[str, Any]:
        """Discard session overrides and reload YAML (syncing live MANUAL session if active)."""
        with self._lock:
            if self._mode == "AUTONOMOUS":
                raise SessionConflictError("Cannot reset config while AUTONOMOUS is active.")
            cfg = self.config_store.reset_session()
            if self._mode == "MANUAL" and self._manual_session is not None:
                self._manual_session.set_trim(cfg.car.steer_trim)
                self._manual_session.set_speed_cap(cfg.car.manual_speed_pct)
            tunable = self.config_store.get_tunable_dict()
        self._emit_snapshot(force=True)
        return tunable

    def stop(self) -> dict[str, Any]:
        """Gracefully stop active AUTONOMOUS or MANUAL session and return to IDLE."""
        with self._lock:
            stop_ev = self._stop_event
            worker = self._worker
            cam_thread = self._camera_thread
            manual_sess = self._manual_session
            sink = self._active_sink
            if stop_ev is not None:
                stop_ev.set()

        if manual_sess is not None:
            try:
                manual_sess.estop()
            except Exception:
                pass
        elif sink is not None:
            try:
                sink.stop()
            except Exception:
                pass

        if worker is not None and worker.is_alive():
            worker.join(timeout=2.0)
        if cam_thread is not None and cam_thread.is_alive():
            cam_thread.join(timeout=1.0)

        with self._lock:
            self._mode = "IDLE"
            self._source = None
            self._camera_active = False
            self._manual_session = None
            self._active_sink = None
            self._stop_event = None
            self._worker = None
            self._camera_thread = None
            self._wheel = 50.0
            self._speed = 0.0
            self._command_state = "IDLE"
        self._emit_snapshot(force=True)
        return self.snapshot()

    def estop(self) -> dict[str, Any]:
        """Immediately halt any active run or manual session within one control cycle."""
        with self._lock:
            self._mode = "ESTOP"
            self._wheel = 50.0
            self._speed = 0.0
            self._command_state = "ESTOP"
            stop_ev = self._stop_event
            worker = self._worker
            cam_thread = self._camera_thread
            manual_sess = self._manual_session
            sink = self._active_sink
            if stop_ev is not None:
                stop_ev.set()

        # Execute hardware stop burst immediately outside lock if possible
        if manual_sess is not None:
            try:
                manual_sess.estop()
            except Exception:
                pass
        elif sink is not None:
            try:
                sink.stop()
            except Exception:
                pass

        if worker is not None and worker.is_alive():
            worker.join(timeout=1.5)
        if cam_thread is not None and cam_thread.is_alive():
            cam_thread.join(timeout=1.0)

        with self._lock:
            self._source = None
            self._camera_active = False
            self._manual_session = None
            self._active_sink = None
            self._stop_event = None
            self._worker = None
            self._camera_thread = None
        self._emit_snapshot(force=True)
        return self.snapshot()

    def close(self) -> None:
        """Cleanly stop active session and release resources on server shutdown."""
        if self._mode in {"AUTONOMOUS", "MANUAL"}:
            self.estop()
