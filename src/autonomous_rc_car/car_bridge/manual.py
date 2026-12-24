"""Reusable pulse/auto-stop manual drive session and POSIX terminal loop."""

from __future__ import annotations

from dataclasses import replace
import select
import sys
import time
from typing import Callable

from autonomous_rc_car.car_bridge.actuator import RCCarActuator
from autonomous_rc_car.car_bridge.camera import CarCameraSource
from autonomous_rc_car.car_bridge.protocol import map_throttle_byte, map_wheel_byte
from autonomous_rc_car.core_pipeline.config import CarConfig, PipelineConfig
from autonomous_rc_car.core_pipeline.contracts import NEUTRAL_STOP, CommandSink, DrivingCommand, clamp_command
from autonomous_rc_car.core_pipeline.recorder import RunRecorder, make_unique_run_dir
from autonomous_rc_car.lane_perception import RoadDetector
from autonomous_rc_car.lane_perception.overlay import LaneOverlayRenderer


class ManualDriveSession:
    """UI-agnostic pulse/auto-stop manual control session (reusable by CLI and web app)."""

    def __init__(
        self,
        cfg: CarConfig,
        actuator: CommandSink,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.cfg = cfg
        self.actuator = actuator
        self._clock = clock or time.monotonic
        self._speed_cap_pct = float(cfg.manual_speed_pct)
        self._steer_trim = int(cfg.steer_trim)
        self._wheel = 50.0
        self._speed = 0.0
        self._reverse = False
        self._state = "IDLE"
        now = self._clock()
        self._last_steer_t = now - float(cfg.manual_idle_timeout_s) - 1.0
        self._last_throttle_t = now - float(cfg.manual_idle_timeout_s) - 1.0
        self._closed = False

    @property
    def speed_cap_pct(self) -> float:
        return self._speed_cap_pct

    def set_speed_cap(self, speed_cap_pct: float) -> float:
        """Set manual speed cap % [5.0..100.0] and clamp active speed if needed."""
        self._speed_cap_pct = max(5.0, min(100.0, float(speed_cap_pct)))
        if self._speed > self._speed_cap_pct:
            self._speed = self._speed_cap_pct
            self.actuator.send(self.current_command())
        return self._speed_cap_pct

    @property
    def steer_trim(self) -> int:
        return self._steer_trim

    def effective_config(self) -> CarConfig:
        """Return CarConfig with live manual trim calibration applied."""
        return replace(self.cfg, steer_trim=self._steer_trim)

    def set_trim(self, trim: int) -> int:
        """Set live steering trim [-64..64], update actuator, and transmit immediately."""
        self._steer_trim = max(-64, min(64, int(trim)))
        updater = getattr(self.actuator, "update_calibration", None)
        if callable(updater):
            updater(steer_trim=self._steer_trim)
        self.actuator.send(self.current_command())
        return self._steer_trim

    def adjust_trim(self, visual_step: int) -> int:
        """Nudge trim visually left (< 0) or right (> 0) accounting for YAML steer_invert."""
        delta = -int(visual_step) if self.cfg.steer_invert else int(visual_step)
        return self.set_trim(self._steer_trim + delta)

    def current_command(self) -> DrivingCommand:
        return clamp_command(DrivingCommand(wheel=self._wheel, speed=self._speed, state=self._state))

    def set_command(
        self, wheel: float, speed: float, *, reverse: bool = False
    ) -> DrivingCommand:
        """Directly set manual Wheel % and Speed % (bounded by speed_cap_pct) and transmit.

        Ignored after estop().
        """
        if self._state == "ESTOP":
            return NEUTRAL_STOP
        now = self._clock()
        safe = clamp_command(
            DrivingCommand(
                wheel=wheel,
                speed=min(float(speed), self._speed_cap_pct),
                state="MANUAL",
            )
        )
        self._wheel = safe.wheel
        self._speed = safe.speed
        self._reverse = bool(reverse) and safe.speed > 0.0
        if self._reverse:
            self._state = "MANUAL_REVERSE"
        elif safe.speed > 0.0 or abs(safe.wheel - 50.0) > 1e-6:
            self._state = "MANUAL"
        else:
            self._state = "IDLE"
        if abs(safe.wheel - 50.0) > 1e-6:
            self._last_steer_t = now
        if safe.speed > 0.0:
            self._last_throttle_t = now
        cmd = self.current_command()
        self.actuator.send(cmd)
        return cmd

    def estop(self) -> DrivingCommand:
        """Immediately halt car via actuator.stop() and end driving for this session."""
        self._wheel = 50.0
        self._speed = 0.0
        self._reverse = False
        self._state = "ESTOP"
        now = self._clock()
        self._last_steer_t = now - float(self.cfg.manual_idle_timeout_s) - 1.0
        self._last_throttle_t = now - float(self.cfg.manual_idle_timeout_s) - 1.0
        self.actuator.stop()
        return NEUTRAL_STOP

    def handle_key(self, key: str) -> tuple[bool, DrivingCommand]:
        """Process a single key command ('w','s','a','d','c','+','-','[',']',' ','q').

        Returns (should_quit, command). Space (E-STOP) and Q both quit.
        """
        if not key:
            return False, self.tick()
        ch = key.lower()
        now = self._clock()

        if ch in {"q", "\x03", " "}:
            return True, self.estop()
        if self._state == "ESTOP":
            return False, NEUTRAL_STOP
        if ch in {"+", "="}:
            self._speed_cap_pct = min(100.0, self._speed_cap_pct + 5.0)
            if self._speed > 0.0:
                self._speed = self._speed_cap_pct
            return False, self.tick()
        if ch in {"-", "_"}:
            self._speed_cap_pct = max(5.0, self._speed_cap_pct - 5.0)
            if self._speed > 0.0:
                self._speed = self._speed_cap_pct
            return False, self.tick()
        if ch == "[":
            self.adjust_trim(-2)
            return False, self.current_command()
        if ch == "]":
            self.adjust_trim(2)
            return False, self.current_command()

        if ch == "w":
            self._reverse = False
            self._speed = self._speed_cap_pct
            self._last_throttle_t = now
            if abs(self._wheel - 50.0) > 1e-6:
                self._last_steer_t = now
            self._state = "MANUAL"
        elif ch == "s":
            self._reverse = True
            self._speed = self._speed_cap_pct
            self._last_throttle_t = now
            if abs(self._wheel - 50.0) > 1e-6:
                self._last_steer_t = now
            self._state = "MANUAL_REVERSE"
        elif ch == "a":
            self._wheel = 15.0
            self._last_steer_t = now
            if self._speed > 0.0:
                self._last_throttle_t = now
            self._state = "MANUAL_REVERSE" if (self._reverse and self._speed > 0.0) else "MANUAL"
        elif ch == "d":
            self._wheel = 85.0
            self._last_steer_t = now
            if self._speed > 0.0:
                self._last_throttle_t = now
            self._state = "MANUAL_REVERSE" if (self._reverse and self._speed > 0.0) else "MANUAL"
        elif ch == "c":
            self._wheel = 50.0
            self._last_steer_t = now - float(self.cfg.manual_idle_timeout_s) - 1.0
            if self._speed > 0.0:
                self._last_throttle_t = now

        cmd = self.current_command()
        self.actuator.send(cmd)
        return False, cmd

    def tick(self) -> DrivingCommand:
        """Apply pulse/auto-stop idle timeout and transmit current manual command."""
        now = self._clock()
        timeout = float(self.cfg.manual_idle_timeout_s)
        if self._speed > 0.0 and (now - self._last_throttle_t) > timeout:
            self._speed = 0.0
            self._reverse = False
        if abs(self._wheel - 50.0) > 1e-6 and (now - self._last_steer_t) > timeout:
            self._wheel = 50.0
        if self._speed == 0.0 and abs(self._wheel - 50.0) <= 1e-6 and self._state != "ESTOP":
            self._state = "IDLE"
        elif self._speed == 0.0 and self._state == "MANUAL_REVERSE":
            self._state = "MANUAL"
        cmd = self.current_command()
        self.actuator.send(cmd)
        return cmd

    def close(self) -> None:
        """Stop car and close underlying actuator idempotently."""
        if self._closed:
            return
        self._closed = True
        try:
            self.estop()
        finally:
            self.actuator.close()


def run_terminal_manual(
    cfg: PipelineConfig,
    dry_run: bool = False,
    no_camera: bool = False,
    max_duration_s: float | None = None,
) -> int:
    """Interactive POSIX terminal manual mode with optional live camera recording."""
    actuator = RCCarActuator(cfg.car, dry_run=dry_run)
    session = ManualDriveSession(cfg.car, actuator)

    camera: CarCameraSource | None = None
    if not no_camera:
        try:
            camera = CarCameraSource(cfg.car, default_fps=cfg.run.default_fps)
        except Exception as exc:
            print(
                f"Warning: camera unavailable ({exc}); continuing in control-only manual mode.",
                file=sys.stderr,
            )

    recorder: RunRecorder | None = None
    detector: RoadDetector | None = None
    overlay: LaneOverlayRenderer | None = None
    if camera is not None and cfg.run.record:
        run_dir = make_unique_run_dir(cfg.run.runs_dir, f"{camera.name}_manual")
        recorder = RunRecorder(
            run_dir=run_dir,
            fps=camera.fps,
            size=camera.size,
            config_snapshot=cfg.to_dict(),
        )
        detector = RoadDetector(cfg.perception)
        overlay = LaneOverlayRenderer(debug_overlay=cfg.perception.debug_overlay, source="car")

    is_tty = sys.stdin.isatty()
    old_term_attrs = None
    if is_tty:
        import termios
        import tty

        fd = sys.stdin.fileno()
        old_term_attrs = termios.tcgetattr(fd)
        tty.setcbreak(fd)

    print(
        f"Manual mode started (dry_run={dry_run}, camera={'on' if camera else 'off'}, "
        f"cap={session.speed_cap_pct:.0f}%). Controls: W=fwd, S=rev, A/D=steer, C=center, +/-=cap, [/]=trim L/R, Space=E-STOP and quit, Q=quit."
    )

    start_t = time.monotonic()
    frames = 0
    try:
        while True:
            if max_duration_s is not None and (time.monotonic() - start_t) >= max_duration_s:
                break

            should_quit = False
            if is_tty:
                ready, _, _ = select.select([sys.stdin], [], [], 0.03)
                if ready:
                    ch = sys.stdin.read(1)
                    should_quit, cmd = session.handle_key(ch)
                    if ch in {"[", "]", "+", "=", "-", "_"}:
                        center_byte = map_wheel_byte(50.0, session.effective_config())
                        print(
                            f"\rCalibration: steer_trim={session.steer_trim} "
                            f"center_byte={center_byte} "
                            f"speed_cap={session.speed_cap_pct:.0f}%   "
                        )
                    elif ch.lower() in {"w", "s", "a", "d", "c", " "}:
                        eff = session.effective_config()
                        sb = map_wheel_byte(cmd.wheel, eff)
                        tb = map_throttle_byte(cmd.speed, eff, reverse=(cmd.state == "MANUAL_REVERSE"))
                        print(
                            f"\rManual: state={cmd.state:<14s} wheel={cmd.wheel:4.0f}% (byte={sb:3d}) "
                            f"speed={cmd.speed:4.0f}% (byte={tb:3d})   ",
                            end="",
                            flush=True,
                        )
                else:
                    cmd = session.tick()
            else:
                time.sleep(0.03)
                cmd = session.tick()

            if should_quit:
                break

            if camera is not None:
                frame = camera.read()
                if frame is not None and recorder is not None and detector is not None and overlay is not None:
                    res = detector.process(frame)
                    vis = overlay.render(frame, res, cmd)
                    recorder.write_frame(frame, vis, cmd)
                    frames += 1
    except KeyboardInterrupt:
        pass
    finally:
        if old_term_attrs is not None:
            import termios

            termios.tcsetattr(sys.stdin.fileno(), termios.TCSAFLUSH, old_term_attrs)
        session.close()
        if session.steer_trim != cfg.car.steer_trim:
            print(
                "\nSave this calibration under car: in config/default.yaml:\n"
                f"  steer_trim: {session.steer_trim}"
            )
        if camera is not None:
            camera.close()
        if recorder is not None:
            from autonomous_rc_car.core_pipeline.contracts import RunSummary

            elapsed = max(time.monotonic() - start_t, 1e-6)
            summary = RunSummary(
                source="car_manual",
                frames=frames,
                duration_s=elapsed,
                mean_fps=frames / elapsed,
                source_fps=camera.fps if camera is not None else cfg.run.default_fps,
                fps_fallback_used=False,
                stopped_reason="manual_exit",
                run_dir=str(recorder.run_dir),
            )
            recorder.close(summary)
            print(f"Manual recording saved: frames={frames} run_dir={recorder.run_dir}")

    return 0
