"""Thread-safe UDP CommandSink with MCU startup arming, watchdog, stop burst, and dry-run."""

from __future__ import annotations

from dataclasses import replace
import socket
import threading
import time

from autonomous_rc_car.car_bridge.protocol import build_control_packet, parse_base_packet
from autonomous_rc_car.core_pipeline.config import CarConfig
from autonomous_rc_car.core_pipeline.contracts import NEUTRAL_STOP, DrivingCommand, clamp_command

_ARMING_PACKET_COUNT = 5


class RCCarActuator:
    """UDP CommandSink enforcing 5x neutral arming, 20 Hz heartbeat, watchdog, and stop bursts."""

    def __init__(self, cfg: CarConfig | None = None, dry_run: bool = False) -> None:
        self._cfg = cfg or CarConfig()
        parse_base_packet(self._cfg.packet_base_hex)
        self._dry_run = bool(dry_run)
        self._lock = threading.Lock()
        self._cmd: DrivingCommand = NEUTRAL_STOP
        self._last_send_t: float = time.monotonic()
        self._packets_sent = 0
        self._watchdog_trips = 0
        self._last_packet: bytes | None = None
        self._closed = False
        self._stopped = False
        self._stop_event = threading.Event()
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None

        if not self._dry_run:
            self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            arming_interval = min(0.05, float(self._cfg.stop_burst_interval_s))
            with self._lock:
                self._emit_neutral_burst(_ARMING_PACKET_COUNT, arming_interval)
            self._thread = threading.Thread(
                target=self._heartbeat_loop,
                name="rc-car-actuator",
                daemon=True,
            )
            self._thread.start()

    @property
    def dry_run(self) -> bool:
        return self._dry_run

    @property
    def packets_sent(self) -> int:
        with self._lock:
            return self._packets_sent

    @property
    def watchdog_trips(self) -> int:
        with self._lock:
            return self._watchdog_trips

    @property
    def last_packet(self) -> bytes | None:
        with self._lock:
            return self._last_packet

    def _transmit_locked(self, cmd: DrivingCommand) -> None:
        if self._dry_run or self._sock is None:
            return
        pkt = build_control_packet(cmd, self._cfg)
        try:
            self._sock.sendto(pkt, (self._cfg.host, self._cfg.port))
            self._packets_sent += 1
            self._last_packet = pkt
        except OSError:
            pass

    def _emit_neutral_burst(self, count: int, interval_s: float) -> None:
        for idx in range(count):
            self._transmit_locked(NEUTRAL_STOP)
            if interval_s > 0.0 and idx + 1 < count:
                time.sleep(interval_s)

    def _heartbeat_loop(self) -> None:
        period = 1.0 / float(self._cfg.send_hz)
        while not self._stop_event.wait(period):
            with self._lock:
                if self._closed:
                    break
                now = time.monotonic()
                if (
                    self._cmd.speed > 0.0
                    and (now - self._last_send_t) > float(self._cfg.watchdog_timeout_s)
                ):
                    self._cmd = NEUTRAL_STOP
                    self._watchdog_trips += 1
                    self._emit_neutral_burst(
                        self._cfg.stop_burst_count, float(self._cfg.stop_burst_interval_s)
                    )
                else:
                    self._transmit_locked(self._cmd)

    def send(self, cmd: DrivingCommand) -> None:
        """Update target DrivingCommand, kick watchdog, and transmit if live. Ignored after stop()."""
        safe = clamp_command(cmd)
        with self._lock:
            if self._closed or self._stopped:
                return
            self._cmd = safe
            self._last_send_t = time.monotonic()
            self._transmit_locked(safe)

    def update_calibration(self, *, steer_trim: int | None = None) -> CarConfig:
        """Update live steering trim [-64..64] and transmit immediately."""
        with self._lock:
            if steer_trim is not None:
                clamped = max(-64, min(64, int(steer_trim)))
                self._cfg = replace(self._cfg, steer_trim=clamped)
            if not self._closed:
                self._transmit_locked(self._cmd)
            return self._cfg

    def stop(self) -> None:
        """Snap to NEUTRAL_STOP and emit stop_burst_count packets. Final: later send() calls are ignored."""
        # set before taking the lock: a send() may be waiting for it during the burst
        self._stopped = True
        with self._lock:
            self._cmd = NEUTRAL_STOP
            self._last_send_t = time.monotonic()
            if not self._dry_run and self._sock is not None:
                self._emit_neutral_burst(
                    self._cfg.stop_burst_count, float(self._cfg.stop_burst_interval_s)
                )

    def close(self) -> None:
        """Idempotently stop car, join heartbeat thread, and close UDP socket."""
        with self._lock:
            if self._closed:
                return
            self._cmd = NEUTRAL_STOP
            if not self._dry_run and self._sock is not None:
                self._emit_neutral_burst(
                    self._cfg.stop_burst_count, float(self._cfg.stop_burst_interval_s)
                )
            self._closed = True
            self._stop_event.set()

        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
