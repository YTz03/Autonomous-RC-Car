"""Unit tests for 005-car-bridge protocol, UDP actuator, latest-frame camera, diagnostics, and manual mode."""

from __future__ import annotations

import errno
import socket
import threading
import time

import cv2
import numpy as np
import pytest

from autonomous_rc_car.car_bridge.actuator import RCCarActuator
from autonomous_rc_car.car_bridge.camera import (
    CarCameraSource,
    check_car_connection,
    probe_rtsp_tcp,
)
from autonomous_rc_car.car_bridge.manual import ManualDriveSession
from autonomous_rc_car.car_bridge.protocol import (
    build_control_packet,
    map_throttle_byte,
    map_wheel_byte,
    parse_base_packet,
)
from autonomous_rc_car.core_pipeline.config import CarConfig
from autonomous_rc_car.core_pipeline.contracts import NEUTRAL_STOP, DrivingCommand


def test_protocol_calibration_and_xor_checksum() -> None:
    cfg = CarConfig()
    base = parse_base_packet(cfg.packet_base_hex)
    assert len(base) == 16
    assert base[0] == 0xCA and base[8] == 0x66 and base[15] == 0x99

    # Neutral stop -> byte 9 = 128, byte 10 = 128, byte 14 = 128 ^ 128 ^ 128 = 128
    pkt_neutral = build_control_packet(NEUTRAL_STOP, cfg)
    assert len(pkt_neutral) == 16
    assert pkt_neutral[9] == 128
    assert pkt_neutral[10] == 128
    assert pkt_neutral[14] == (pkt_neutral[9] ^ pkt_neutral[10] ^ pkt_neutral[11])

    # Unit-calibrated steer_trim = -21 -> straight byte 107
    assert map_wheel_byte(50.0, CarConfig(steer_trim=-21)) == 107

    # Full left (0%) and full right (100%)
    assert map_wheel_byte(0.0, cfg) == 64
    assert map_wheel_byte(100.0, cfg) == 192

    # Steering inversion & trim clamping
    cfg_inv = CarConfig(steer_invert=True, steer_trim=6, steer_min_byte=70, steer_max_byte=185)
    assert map_wheel_byte(0.0, cfg_inv) == 185
    assert map_wheel_byte(100.0, cfg_inv) == 70
    assert map_wheel_byte(50.0, cfg_inv) == 134

    # Throttle: 0% -> strict throttle_stop (never deadband); >0% -> deadband..max
    assert map_throttle_byte(0.0, cfg) == 128
    assert map_throttle_byte(1.0, cfg) >= 138
    assert map_throttle_byte(100.0, cfg) == 180

    # Reverse throttle (manual-only): 0% -> 128; >0% mirrors symmetrically below 128
    assert map_throttle_byte(0.0, cfg, reverse=True) == 128
    assert map_throttle_byte(1.0, cfg, reverse=True) <= 118
    assert map_throttle_byte(100.0, cfg, reverse=True) == 76

    pkt_rev = build_control_packet(
        DrivingCommand(wheel=50.0, speed=50.0, state="MANUAL_REVERSE"), cfg
    )
    assert pkt_rev[10] < 128
    assert pkt_rev[14] == (pkt_rev[9] ^ pkt_rev[10] ^ pkt_rev[11])

    pkt_drive = build_control_packet(DrivingCommand(wheel=25.0, speed=50.0, state="DRIVING"), cfg)
    assert pkt_drive[9] == 96
    assert pkt_drive[10] == 159
    assert pkt_drive[14] == (pkt_drive[9] ^ pkt_drive[10] ^ pkt_drive[11])

    with pytest.raises(ValueError, match="16 bytes"):
        parse_base_packet("ca 47")


def _drain_udp(sock: socket.socket, timeout_s: float = 0.05) -> list[bytes]:
    sock.settimeout(timeout_s)
    pkts: list[bytes] = []
    while True:
        try:
            data, _ = sock.recvfrom(64)
            pkts.append(data)
        except TimeoutError:
            break
    return pkts


def test_actuator_udp_heartbeat_watchdog_stop_burst_and_dry_run() -> None:
    # Dry-run enforces 0 UDP packets (including 0 arming packets)
    act_dry = RCCarActuator(CarConfig(port=23999), dry_run=True)
    act_dry.send(DrivingCommand(wheel=30.0, speed=60.0, state="DRIVING"))
    act_dry.stop()
    act_dry.close()
    assert act_dry.dry_run is True
    assert act_dry.packets_sent == 0
    assert act_dry.last_packet is None

    # Live loopback UDP receiver
    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx.bind(("127.0.0.1", 0))
    port = rx.getsockname()[1]
    try:
        cfg = CarConfig(
            host="127.0.0.1",
            port=port,
            send_hz=50.0,
            watchdog_timeout_s=0.10,
            stop_burst_count=6,
            stop_burst_interval_s=0.004,
        )
        act = RCCarActuator(cfg, dry_run=False)
        arming_pkts = _drain_udp(rx, timeout_s=0.015)
        assert len(arming_pkts) >= 5
        assert all(p[9] == 128 and p[10] == 128 for p in arming_pkts[:5])

        act.send(DrivingCommand(wheel=25.0, speed=50.0, state="DRIVING"))
        time.sleep(0.05)
        pkts = _drain_udp(rx, timeout_s=0.02)
        assert len(pkts) >= 2
        assert any(p[9] == 96 and p[10] == 159 for p in pkts)

        # Wait past watchdog_timeout_s without kicking -> watchdog trips and emits stop burst
        time.sleep(0.22)
        assert act.watchdog_trips >= 1
        wd_pkts = _drain_udp(rx, timeout_s=0.02)
        assert any(p[9] == 128 and p[10] == 128 for p in wd_pkts)

        # Explicit stop() sends full stop_burst_count neutral packets
        _drain_udp(rx, timeout_s=0.005)
        act.send(DrivingCommand(wheel=75.0, speed=40.0, state="DRIVING"))
        _drain_udp(rx, timeout_s=0.005)
        act.stop()
        burst = _drain_udp(rx, timeout_s=0.02)
        neutral_burst = [p for p in burst if p[9] == 128 and p[10] == 128]
        assert len(neutral_burst) >= 6

        # Live calibration update shifts neutral steering byte immediately
        _drain_udp(rx, timeout_s=0.005)
        act.update_calibration(steer_trim=-10)
        cal_pkts = _drain_udp(rx, timeout_s=0.02)
        assert any(p[9] == 118 and p[10] == 128 for p in cal_pkts)

        act.close()
        act.close()
    finally:
        rx.close()


class _FakeCapture:
    def __init__(self, frames: list[np.ndarray], delay_s: float = 0.002, stall_after: bool = False) -> None:
        self._frames = list(frames)
        self._delay_s = delay_s
        self._stall_after = stall_after
        self._idx = 0
        self._opened = True

    def isOpened(self) -> bool:
        return self._opened

    def get(self, prop: int) -> float:
        if prop == cv2.CAP_PROP_FPS:
            return 30.0
        return 0.0

    def read(self):
        if not self._opened:
            return False, None
        time.sleep(self._delay_s)
        if self._idx < len(self._frames):
            img = self._frames[self._idx]
            self._idx += 1
            return True, img
        if self._stall_after:
            while self._opened:
                time.sleep(0.02)
        return False, None

    def release(self) -> None:
        self._opened = False


def test_camera_source_latest_frame_and_stream_timeout() -> None:
    imgs = [np.full((60, 80, 3), k * 20, dtype=np.uint8) for k in range(1, 11)]
    cam = CarCameraSource(
        CarConfig(stream_timeout_s=0.4),
        capture_factory=lambda _url: _FakeCapture(imgs, delay_s=0.003),
    )
    assert cam.name == "car"
    assert cam.fps == 30.0
    assert cam.size == (80, 60)

    time.sleep(0.05)
    f1 = cam.read()
    assert f1 is not None
    assert cam.frames_dropped >= 1
    cam.close()
    cam.close()

    # Stream stall -> read() returns None cleanly within stream_timeout_s
    stall_cam = CarCameraSource(
        CarConfig(stream_timeout_s=0.12),
        capture_factory=lambda _url: _FakeCapture([imgs[0]], delay_s=0.005, stall_after=True),
    )
    assert stall_cam.read() is not None
    t0 = time.monotonic()
    assert stall_cam.read() is None
    assert time.monotonic() - t0 <= 0.35
    stall_cam.close()

    # Unopened stream raises RuntimeError
    class _ClosedCap(_FakeCapture):
        def isOpened(self) -> bool:
            return False

    with pytest.raises(RuntimeError, match="Failed to open"):
        CarCameraSource(CarConfig(), capture_factory=lambda _u: _ClosedCap([]))


def test_camera_tcp_probe_and_check_car_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    # Refused -> Local Network permission hint
    def _refuse(*_args, **_kwargs):
        raise ConnectionRefusedError(errno.ECONNREFUSED, "Connection refused")

    monkeypatch.setattr(socket, "create_connection", _refuse)
    with pytest.raises(RuntimeError, match="Local Network"):
        probe_rtsp_tcp("rtsp://172.16.11.1/live/ch00_1", timeout_s=0.5)

    ok_refused, msg_refused = check_car_connection(CarConfig(), timeout_s=0.5)
    assert ok_refused is False
    assert "Local Network" in msg_refused

    # Timeout -> Wi-Fi hint
    def _timeout(*_args, **_kwargs):
        raise TimeoutError("timed out")

    monkeypatch.setattr(socket, "create_connection", _timeout)
    with pytest.raises(RuntimeError, match="Wi-Fi"):
        probe_rtsp_tcp("rtsp://172.16.11.1/live/ch00_1", timeout_s=0.5)

    monkeypatch.undo()

    # Loopback mock RTSP server returning 200 OK then 406
    def _serve_once(response: bytes) -> tuple[int, threading.Thread]:
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        port = srv.getsockname()[1]

        def _worker() -> None:
            conn, _ = srv.accept()
            with conn:
                conn.recv(1024)
                conn.sendall(response)
            srv.close()

        t = threading.Thread(target=_worker, daemon=True)
        t.start()
        return port, t

    p_ok, t_ok = _serve_once(b"RTSP/1.0 200 OK\r\nCSeq: 1\r\n\r\n")
    ok, msg = check_car_connection(
        CarConfig(stream_url=f"rtsp://127.0.0.1:{p_ok}/live/ch00_1"), timeout_s=1.0
    )
    t_ok.join(timeout=1.0)
    assert ok is True and "200 OK" in msg

    p_err, t_err = _serve_once(b"RTSP/1.0 406 Not Acceptable\r\nCSeq: 1\r\n\r\n")
    ok2, msg2 = check_car_connection(
        CarConfig(stream_url=f"rtsp://127.0.0.1:{p_err}/live/ch00_1"), timeout_s=1.0
    )
    t_err.join(timeout=1.0)
    assert ok2 is False and "406" in msg2


def test_camera_source_real_videocapture_closes_without_deadlock() -> None:
    t0 = time.monotonic()
    cam = CarCameraSource(CarConfig(stream_url="data/videos/4.mp4", stream_timeout_s=1.0))
    try:
        frame = cam.read()
        assert frame is not None
    finally:
        cam.close()
    assert time.monotonic() - t0 < 3.0


class _FakeClock:
    def __init__(self) -> None:
        self.t = 10.0

    def __call__(self) -> float:
        return self.t


class _RecordingSink:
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


def test_manual_drive_session_pulse_autostop_and_estop() -> None:
    assert CarConfig().manual_idle_timeout_s == 0.45
    clk = _FakeClock()
    sink = _RecordingSink()
    cfg = CarConfig(manual_speed_pct=40.0, manual_idle_timeout_s=0.35)
    sess = ManualDriveSession(cfg, sink, clock=clk)

    # Speed cap adjustment
    _, cmd = sess.handle_key("+")
    assert sess.speed_cap_pct == 45.0
    _, cmd = sess.handle_key("-")
    assert sess.speed_cap_pct == 40.0

    # Live [ / ] trim adjustment (respects YAML steer_invert)
    assert sess.steer_trim == 0
    sess.handle_key("[")
    assert sess.steer_trim == -2
    sess.handle_key("]")
    assert sess.steer_trim == 0
    assert sess.set_trim(999) == 64
    assert sess.set_trim(-999) == -64
    sess.set_trim(0)

    sess_inv = ManualDriveSession(CarConfig(steer_invert=True), sink, clock=clk)
    sess_inv.handle_key("[")
    assert sess_inv.steer_trim == 2

    # W + A drives forward-left even when macOS repeats only A for > manual_idle_timeout_s
    quit_flag, cmd = sess.handle_key("w")
    assert not quit_flag and cmd.speed == 40.0 and cmd.wheel == 50.0
    clk.t += 0.25
    _, cmd = sess.handle_key("a")
    assert cmd.wheel < 50.0 and cmd.speed == 40.0
    clk.t += 0.25
    _, cmd = sess.handle_key("a")
    assert cmd.wheel == 15.0 and cmd.speed == 40.0
    _, cmd = sess.handle_key("c")
    assert cmd.wheel == 50.0 and cmd.speed == 40.0

    # Reverse order: press A then repeat W -> W keeps turn alive too
    _, cmd = sess.handle_key("a")
    assert cmd.wheel == 15.0 and cmd.speed == 40.0
    clk.t += 0.25
    _, cmd = sess.handle_key("w")
    clk.t += 0.25
    _, cmd = sess.handle_key("w")
    assert cmd.wheel == 15.0 and cmd.speed == 40.0
    _, cmd = sess.handle_key("c")
    assert cmd.wheel == 50.0 and cmd.speed == 40.0

    # Advance past idle timeout -> auto-returns to neutral stop
    clk.t += 0.40
    cmd = sess.tick()
    assert cmd.wheel == 50.0 and cmd.speed == 0.0 and cmd.state == "IDLE"

    # S drives reverse (+ A preserves MANUAL_REVERSE while steering), auto-stops after idle
    _, cmd = sess.handle_key("s")
    assert cmd.state == "MANUAL_REVERSE" and cmd.speed == 40.0
    _, cmd = sess.handle_key("a")
    assert cmd.state == "MANUAL_REVERSE" and cmd.wheel < 50.0
    clk.t += 0.40
    cmd = sess.tick()
    assert cmd.wheel == 50.0 and cmd.speed == 0.0 and cmd.state == "IDLE"

    # Direct web-app reusable set_command() stops immediately on keyup (50.0, 0.0)
    cmd = sess.set_command(50.0, 30.0, reverse=True)
    assert cmd.state == "MANUAL_REVERSE" and cmd.speed == 30.0
    cmd = sess.set_command(80.0, 90.0)
    assert cmd.wheel == 80.0 and cmd.speed == 40.0 and cmd.state == "MANUAL"
    cmd = sess.set_command(50.0, 0.0)
    assert cmd.wheel == 50.0 and cmd.speed == 0.0 and cmd.state == "IDLE"

    _, cmd = sess.handle_key(" ")
    assert cmd.wheel == 50.0 and cmd.speed == 0.0 and sink.stopped == 1

    quit_flag, _ = sess.handle_key("q")
    assert quit_flag is True and sink.stopped == 2
    sess.close()
    assert sink.closed == 1


def test_default_capture_factory_sets_low_latency_rtsp_options(monkeypatch: pytest.MonkeyPatch) -> None:
    import os
    from autonomous_rc_car.car_bridge import camera as cam_mod

    captured_calls: list[tuple[tuple[object, ...], str | None]] = []

    class _FakeCap:
        def isOpened(self) -> bool:
            return True

        def set(self, *_args) -> bool:
            return True

        def release(self) -> None:
            pass

    def _fake_vc(*args):
        captured_calls.append((args, os.environ.get("OPENCV_FFMPEG_CAPTURE_OPTIONS")))
        return _FakeCap()

    monkeypatch.setattr(cam_mod.cv2, "VideoCapture", _fake_vc)
    cap = cam_mod._default_capture_factory("rtsp://172.16.11.1/live/ch00_1")
    assert cap.isOpened()
    assert len(captured_calls) == 1
    args, opts = captured_calls[0]
    assert args[0] == "rtsp://172.16.11.1/live/ch00_1"
    assert args[1] == cv2.CAP_FFMPEG
    if hasattr(cv2, "CAP_PROP_N_THREADS"):
        assert args[2] == [cv2.CAP_PROP_N_THREADS, 1]
    assert opts is not None
    for token in (
        "rtsp_transport;tcp",
        "fflags;nobuffer",
        "flags;low_delay",
        "max_delay;0",
        "reorder_queue_size;0",
    ):
        assert token in opts
