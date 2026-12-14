"""16-byte XOR-checksummed UDP packet builder and calibration for the Wi-Fi RC car."""

from __future__ import annotations

import math

from autonomous_rc_car.core_pipeline.config import CarConfig
from autonomous_rc_car.core_pipeline.contracts import DrivingCommand, clamp_command


def parse_base_packet(hex_str: str) -> bytes:
    """Parse hex string into an exact 16-byte base packet."""
    if not isinstance(hex_str, str) or not hex_str.strip():
        raise ValueError("packet_base_hex must be a non-empty hex string")
    raw = bytes.fromhex(hex_str)
    if len(raw) != 16:
        raise ValueError(f"packet_base_hex must decode to 16 bytes, got {len(raw)}")
    return raw


def map_wheel_byte(wheel: float, cfg: CarConfig) -> int:
    """Convert Wheel % [0..100] (50=straight) to clamped native steering byte."""
    w = 50.0 if not math.isfinite(wheel) else max(0.0, min(100.0, float(wheel)))
    sign = -1.0 if cfg.steer_invert else 1.0
    raw = cfg.steer_center + sign * ((w - 50.0) / 50.0) * cfg.steer_half_range + cfg.steer_trim
    val = int(round(raw))
    return max(cfg.steer_min_byte, min(cfg.steer_max_byte, val))


def map_throttle_byte(speed: float, cfg: CarConfig, *, reverse: bool = False) -> int:
    """Convert Speed % [0..100] (0=stop) to clamped native throttle byte."""
    if not math.isfinite(speed) or speed <= 0.0:
        return cfg.throttle_stop
    s = max(0.0, min(100.0, float(speed)))
    if not reverse:
        raw = cfg.throttle_deadband + (s / 100.0) * (cfg.throttle_max - cfg.throttle_deadband)
        val = int(round(raw))
        return max(cfg.throttle_stop, min(cfg.throttle_max, val))

    deadband_delta = cfg.throttle_deadband - cfg.throttle_stop
    max_delta = cfg.throttle_max - cfg.throttle_stop
    rev_deadband = max(0, cfg.throttle_stop - deadband_delta)
    rev_min = max(0, cfg.throttle_stop - max_delta)
    raw = rev_deadband - (s / 100.0) * (rev_deadband - rev_min)
    val = int(round(raw))
    return max(rev_min, min(cfg.throttle_stop, val))


def build_control_packet(cmd: DrivingCommand, cfg: CarConfig) -> bytes:
    """Build 16-byte XOR-checksummed UDP packet for DrivingCommand."""
    safe = clamp_command(cmd)
    pkt = bytearray(parse_base_packet(cfg.packet_base_hex))
    pkt[9] = map_wheel_byte(safe.wheel, cfg)
    pkt[10] = map_throttle_byte(safe.speed, cfg, reverse=(safe.state == "MANUAL_REVERSE"))
    pkt[14] = pkt[9] ^ pkt[10] ^ pkt[11]
    return bytes(pkt)
