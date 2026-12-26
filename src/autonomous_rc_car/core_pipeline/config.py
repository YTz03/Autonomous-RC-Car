"""External YAML configuration loading, merging, and upfront validation."""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ALLOWED_TOP_SECTIONS = frozenset({"run", "perception", "control", "sim", "car", "app"})
ALLOWED_RUN_KEYS = frozenset(
    {"source", "video_path", "realtime", "max_duration_s", "record", "runs_dir", "default_fps"}
)
ALLOWED_SOURCES = frozenset({"video", "sim", "car"})
ALLOWED_CAR_KEYS = frozenset(
    {
        "stream_url",
        "host",
        "port",
        "send_hz",
        "watchdog_timeout_s",
        "stream_timeout_s",
        "camera_fps",
        "stop_burst_count",
        "stop_burst_interval_s",
        "packet_base_hex",
        "steer_invert",
        "steer_trim",
        "steer_center",
        "steer_half_range",
        "steer_min_byte",
        "steer_max_byte",
        "throttle_stop",
        "throttle_deadband",
        "throttle_max",
        "manual_speed_pct",
        "manual_idle_timeout_s",
    }
)
ALLOWED_PERCEPTION_KEYS = frozenset(
    {
        "lane_width_m",
        "contrast_threshold",
        "debug_overlay",
    }
)
ALLOWED_CONTROL_KEYS = frozenset(
    {
        "max_speed",
        "max_steer_rate_per_s",
        "max_accel_rate_per_s",
        "max_decel_rate_per_s",
        "min_confidence",
        "caution_confidence",
        "straight_speed",
        "corner_speed",
        "line_distance",
        "line_weight",
        "full_speed_room",
        "corner_ease",
        "brake_distance",
    }
)
ALLOWED_SIM_KEYS = frozenset(
    {
        "track",
        "width",
        "height",
        "fps",
        "lane_width_m",
        "realism",
        "camera_tilt_spread_deg",
        "seed",
        "max_duration_s",
    }
)
ALLOWED_SIM_TRACKS = frozenset(
    {
        "white",
        "white_reverse",
        "pink",
        "pink_reverse",
    }
)


# lowest and highest value of the numbers a training may change; a run may set max_speed from 0
TRAINED_LIMITS = {
    "max_speed": (20.0, 100.0),
    "straight_speed": (4.0, 16.0),
    "corner_speed": (1.4, 3.4),
    "line_distance": (0.15, 0.42),
    "line_weight": (4.0, 40.0),
    "full_speed_room": (0.06, 0.30),
    "corner_ease": (0.8, 2.2),
    "brake_distance": (1.0, 3.0),
}


class ConfigError(ValueError):
    """Raised when configuration loading or validation fails."""


@dataclass(frozen=True)
class RunConfig:
    """Validated runtime settings for pipeline execution."""

    source: str = "video"
    video_path: str = "tests/data/videos/4.mp4"
    realtime: bool = False
    max_duration_s: float | None = None
    record: bool = True
    runs_dir: str = "runs"
    default_fps: float = 30.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "video_path": self.video_path,
            "realtime": self.realtime,
            "max_duration_s": self.max_duration_s,
            "record": self.record,
            "runs_dir": self.runs_dir,
            "default_fps": self.default_fps,
        }


@dataclass(frozen=True)
class PerceptionConfig:
    """Validated settings for lane perception and overlay."""

    lane_width_m: float = 0.30
    contrast_threshold: float = 25.0
    debug_overlay: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "lane_width_m": self.lane_width_m,
            "contrast_threshold": self.contrast_threshold,
            "debug_overlay": self.debug_overlay,
        }


@dataclass(frozen=True)
class ControlConfig:
    """Validated settings for driving control and fail-safe."""

    max_speed: float = 70.0
    max_steer_rate_per_s: float = 220.0
    max_accel_rate_per_s: float = 120.0
    max_decel_rate_per_s: float = 250.0
    min_confidence: float = 0.30
    caution_confidence: float = 0.65
    # speeds are in camera heights per second, distances in shares of the road width
    straight_speed: float = 6.0  # on a free straight
    corner_speed: float = 2.1  # in the tightest turn
    line_distance: float = 0.30  # wheels should stay at least this far inside the lines
    line_weight: float = 12.0  # how much it minds coming closer than that
    full_speed_room: float = 0.14  # free room beside the wheels that allows full speed
    corner_ease: float = 1.25  # how soon it speeds up when a turn gets less tight
    brake_distance: float = 1.6  # how early it slows down before a corner

    def to_dict(self) -> dict[str, Any]:
        return {
            "max_speed": self.max_speed,
            "max_steer_rate_per_s": self.max_steer_rate_per_s,
            "max_accel_rate_per_s": self.max_accel_rate_per_s,
            "max_decel_rate_per_s": self.max_decel_rate_per_s,
            "min_confidence": self.min_confidence,
            "caution_confidence": self.caution_confidence,
            "straight_speed": self.straight_speed,
            "corner_speed": self.corner_speed,
            "line_distance": self.line_distance,
            "line_weight": self.line_weight,
            "full_speed_room": self.full_speed_room,
            "corner_ease": self.corner_ease,
            "brake_distance": self.brake_distance,
        }


@dataclass(frozen=True)
class SimConfig:
    """Validated settings for the flat-world FPV simulator."""

    track: str = "white"
    width: int = 640
    height: int = 360
    fps: float = 25.0
    lane_width_m: float = 0.30
    realism: bool = True
    # each seed tilts the camera up or down by at most this; 0 turns it off
    camera_tilt_spread_deg: float = 1.5
    seed: int = 42
    max_duration_s: float = 60.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "track": self.track,
            "width": self.width,
            "height": self.height,
            "fps": self.fps,
            "lane_width_m": self.lane_width_m,
            "realism": self.realism,
            "camera_tilt_spread_deg": self.camera_tilt_spread_deg,
            "seed": self.seed,
            "max_duration_s": self.max_duration_s,
        }


@dataclass(frozen=True)
class CarConfig:
    """Validated settings for the physical Wi-Fi RC car bridge and safety layer."""

    stream_url: str = "rtsp://172.16.11.1/live/ch00_1"
    host: str = "172.16.11.1"
    port: int = 23458
    send_hz: float = 20.0
    watchdog_timeout_s: float = 0.30
    stream_timeout_s: float = 1.50
    camera_fps: float = 25.0
    stop_burst_count: int = 10
    stop_burst_interval_s: float = 0.05
    packet_base_hex: str = "ca 47 d5 00 00 00 00 00 66 80 80 80 00 00 80 99"
    steer_invert: bool = False
    steer_trim: int = 0
    steer_center: int = 128
    steer_half_range: int = 64
    steer_min_byte: int = 0
    steer_max_byte: int = 255
    throttle_stop: int = 128
    throttle_deadband: int = 138
    throttle_max: int = 180
    manual_speed_pct: float = 40.0
    manual_idle_timeout_s: float = 0.45

    def to_dict(self) -> dict[str, Any]:
        return {
            "stream_url": self.stream_url,
            "host": self.host,
            "port": self.port,
            "send_hz": self.send_hz,
            "watchdog_timeout_s": self.watchdog_timeout_s,
            "stream_timeout_s": self.stream_timeout_s,
            "camera_fps": self.camera_fps,
            "stop_burst_count": self.stop_burst_count,
            "stop_burst_interval_s": self.stop_burst_interval_s,
            "packet_base_hex": self.packet_base_hex,
            "steer_invert": self.steer_invert,
            "steer_trim": self.steer_trim,
            "steer_center": self.steer_center,
            "steer_half_range": self.steer_half_range,
            "steer_min_byte": self.steer_min_byte,
            "steer_max_byte": self.steer_max_byte,
            "throttle_stop": self.throttle_stop,
            "throttle_deadband": self.throttle_deadband,
            "throttle_max": self.throttle_max,
            "manual_speed_pct": self.manual_speed_pct,
            "manual_idle_timeout_s": self.manual_idle_timeout_s,
        }


@dataclass(frozen=True)
class PipelineConfig:
    """Top-level configuration preserving future feature sections in extras."""

    run: RunConfig
    perception: PerceptionConfig = field(default_factory=PerceptionConfig)
    control: ControlConfig = field(default_factory=ControlConfig)
    sim: SimConfig = field(default_factory=SimConfig)
    car: CarConfig = field(default_factory=CarConfig)
    extras: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "run": self.run.to_dict(),
            "perception": self.perception.to_dict(),
            "control": self.control.to_dict(),
            "sim": self.sim.to_dict(),
            "car": self.car.to_dict(),
        }
        for key, value in self.extras.items():
            data[key] = copy.deepcopy(value)
        return data


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    for key, val in override.items():
        if isinstance(val, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], val)
        else:
            merged[key] = copy.deepcopy(val)
    return merged


def _load_yaml_dict(path: Path, label: str) -> dict[str, Any]:
    if not path.exists() or not path.is_file():
        raise ConfigError(f"{label} config file not found: {path}")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigError(f"Malformed YAML in {label} config ({path}): {exc}") from exc
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ConfigError(f"{label} config ({path}) must be a YAML mapping")
    return raw


def _validate_bool(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise ConfigError(f"Invalid config '{name}': expected boolean, got {value!r}")
    return value


def _validate_positive_float(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"Invalid config '{name}': expected positive number, got {value!r}")
    num = float(value)
    if not (math.isfinite(num) and num > 0.0):
        raise ConfigError(f"Invalid config '{name}': must be > 0, got {value!r}")
    return num


def _validate_int_min(value: Any, name: str, min_val: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"Invalid config '{name}': expected integer >= {min_val}, got {value!r}")
    if value < min_val:
        raise ConfigError(f"Invalid config '{name}': must be >= {min_val}, got {value!r}")
    return value


def _validate_float_range(
    value: Any,
    name: str,
    low: float,
    high: float,
    *,
    low_inclusive: bool = True,
    high_inclusive: bool = True,
) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"Invalid config '{name}': expected number, got {value!r}")
    num = float(value)
    if not math.isfinite(num):
        raise ConfigError(f"Invalid config '{name}': must be finite, got {value!r}")
    low_ok = num >= low if low_inclusive else num > low
    high_ok = num <= high if high_inclusive else num < high
    if not (low_ok and high_ok):
        lb = "[" if low_inclusive else "("
        rb = "]" if high_inclusive else ")"
        raise ConfigError(f"Invalid config '{name}': must be in {lb}{low}, {high}{rb}, got {value!r}")
    return num


def _parse_perception_config(raw_section: Any) -> PerceptionConfig:
    if raw_section is None:
        return PerceptionConfig()
    if not isinstance(raw_section, dict):
        raise ConfigError("Invalid 'perception' section: must be a mapping")

    unknown_keys = set(raw_section.keys()) - ALLOWED_PERCEPTION_KEYS
    if unknown_keys:
        raise ConfigError(
            f"Unknown key(s) in 'perception' config: {', '.join(sorted(unknown_keys))}"
        )

    lane_width_m = _validate_positive_float(
        raw_section.get("lane_width_m", 0.30), "perception.lane_width_m"
    )
    contrast_threshold = _validate_positive_float(
        raw_section.get("contrast_threshold", 25.0), "perception.contrast_threshold"
    )
    debug_overlay = _validate_bool(
        raw_section.get("debug_overlay", False), "perception.debug_overlay"
    )

    return PerceptionConfig(
        lane_width_m=lane_width_m,
        contrast_threshold=contrast_threshold,
        debug_overlay=debug_overlay,
    )


def _parse_control_config(raw_section: Any) -> ControlConfig:
    if raw_section is None:
        return ControlConfig()
    if not isinstance(raw_section, dict):
        raise ConfigError("Invalid 'control' section: must be a mapping")

    unknown_keys = set(raw_section.keys()) - ALLOWED_CONTROL_KEYS
    if unknown_keys:
        raise ConfigError(
            f"Unknown key(s) in 'control' config: {', '.join(sorted(unknown_keys))}"
        )

    max_speed = _validate_float_range(
        raw_section.get("max_speed", 70.0), "control.max_speed", 0.0, 100.0
    )
    max_steer_rate_per_s = _validate_positive_float(
        raw_section.get("max_steer_rate_per_s", 220.0), "control.max_steer_rate_per_s"
    )
    max_accel_rate_per_s = _validate_positive_float(
        raw_section.get("max_accel_rate_per_s", 120.0), "control.max_accel_rate_per_s"
    )
    max_decel_rate_per_s = _validate_positive_float(
        raw_section.get("max_decel_rate_per_s", 250.0), "control.max_decel_rate_per_s"
    )
    min_confidence = _validate_float_range(
        raw_section.get("min_confidence", 0.30),
        "control.min_confidence",
        0.0,
        1.0,
        high_inclusive=False,
    )
    caution_confidence = _validate_float_range(
        raw_section.get("caution_confidence", 0.65),
        "control.caution_confidence",
        0.0,
        1.0,
        low_inclusive=False,
    )
    if min_confidence >= caution_confidence:
        raise ConfigError(
            "Invalid config 'control.min_confidence': must be < caution_confidence"
        )
    driving = {
        name: _validate_float_range(raw_section.get(name, getattr(ControlConfig, name)), f"control.{name}", *limits)
        for name, limits in TRAINED_LIMITS.items()
        if name != "max_speed"
    }

    return ControlConfig(
        max_speed=max_speed,
        max_steer_rate_per_s=max_steer_rate_per_s,
        max_accel_rate_per_s=max_accel_rate_per_s,
        max_decel_rate_per_s=max_decel_rate_per_s,
        min_confidence=min_confidence,
        caution_confidence=caution_confidence,
        **driving,
    )


def _parse_sim_config(raw_section: Any) -> SimConfig:
    if raw_section is None:
        return SimConfig()
    if not isinstance(raw_section, dict):
        raise ConfigError("Invalid 'sim' section: must be a mapping")

    unknown_keys = set(raw_section.keys()) - ALLOWED_SIM_KEYS
    if unknown_keys:
        raise ConfigError(
            f"Unknown key(s) in 'sim' config: {', '.join(sorted(unknown_keys))}"
        )

    track = raw_section.get("track", "white")
    if not isinstance(track, str) or track not in ALLOWED_SIM_TRACKS:
        raise ConfigError(f"Invalid config 'sim.track': {track!r}")

    width = _validate_int_min(raw_section.get("width", 640), "sim.width", 160)
    height = _validate_int_min(raw_section.get("height", 360), "sim.height", 120)
    fps = _validate_positive_float(raw_section.get("fps", 25.0), "sim.fps")
    lane_width_m = _validate_float_range(
        raw_section.get("lane_width_m", 0.30),
        "sim.lane_width_m",
        0.05,
        2.0,
        low_inclusive=False,
    )
    realism = _validate_bool(raw_section.get("realism", True), "sim.realism")
    camera_tilt_spread_deg = _validate_float_range(
        raw_section.get("camera_tilt_spread_deg", 1.5), "sim.camera_tilt_spread_deg", 0.0, 10.0
    )
    seed = _validate_int_min(raw_section.get("seed", 42), "sim.seed", 0)
    max_duration_s = _validate_positive_float(
        raw_section.get("max_duration_s", 60.0), "sim.max_duration_s"
    )

    return SimConfig(
        track=track,
        width=width,
        height=height,
        fps=fps,
        lane_width_m=lane_width_m,
        realism=realism,
        camera_tilt_spread_deg=camera_tilt_spread_deg,
        seed=seed,
        max_duration_s=max_duration_s,
    )


def _validate_int_range(value: Any, name: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(
            f"Invalid config '{name}': expected integer in [{low}, {high}], got {value!r}"
        )
    if value < low or value > high:
        raise ConfigError(f"Invalid config '{name}': must be in [{low}, {high}], got {value!r}")
    return value


def _validate_non_empty_str(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"Invalid config '{name}': must be a non-empty string, got {value!r}")
    return value


def _parse_car_config(raw_section: Any) -> CarConfig:
    if raw_section is None:
        return CarConfig()
    if not isinstance(raw_section, dict):
        raise ConfigError("Invalid 'car' section: must be a mapping")

    unknown_keys = set(raw_section.keys()) - ALLOWED_CAR_KEYS
    if unknown_keys:
        raise ConfigError(
            f"Unknown key(s) in 'car' config: {', '.join(sorted(unknown_keys))}"
        )

    stream_url = _validate_non_empty_str(
        raw_section.get("stream_url", "rtsp://172.16.11.1/live/ch00_1"), "car.stream_url"
    )
    host = _validate_non_empty_str(raw_section.get("host", "172.16.11.1"), "car.host")
    port = _validate_int_range(raw_section.get("port", 23458), "car.port", 1, 65535)
    send_hz = _validate_float_range(
        raw_section.get("send_hz", 20.0), "car.send_hz", 0.0, 100.0, low_inclusive=False
    )
    watchdog_timeout_s = _validate_float_range(
        raw_section.get("watchdog_timeout_s", 0.30),
        "car.watchdog_timeout_s",
        0.0,
        5.0,
        low_inclusive=False,
    )
    stream_timeout_s = _validate_float_range(
        raw_section.get("stream_timeout_s", 1.50),
        "car.stream_timeout_s",
        0.0,
        10.0,
        low_inclusive=False,
    )
    camera_fps = _validate_float_range(
        raw_section.get("camera_fps", 25.0), "car.camera_fps", 1.0, 120.0
    )
    stop_burst_count = _validate_int_range(
        raw_section.get("stop_burst_count", 10), "car.stop_burst_count", 1, 50
    )
    stop_burst_interval_s = _validate_float_range(
        raw_section.get("stop_burst_interval_s", 0.05), "car.stop_burst_interval_s", 0.0, 0.5
    )

    packet_base_hex = _validate_non_empty_str(
        raw_section.get("packet_base_hex", "ca 47 d5 00 00 00 00 00 66 80 80 80 00 00 80 99"),
        "car.packet_base_hex",
    )
    try:
        parsed_pkt = bytes.fromhex(packet_base_hex)
    except ValueError as exc:
        raise ConfigError(f"Invalid config 'car.packet_base_hex': {exc}") from exc
    if len(parsed_pkt) != 16:
        raise ConfigError(
            f"Invalid config 'car.packet_base_hex': must decode to 16 bytes, got {len(parsed_pkt)}"
        )

    steer_invert = _validate_bool(raw_section.get("steer_invert", False), "car.steer_invert")
    steer_trim = _validate_int_range(raw_section.get("steer_trim", 0), "car.steer_trim", -64, 64)
    steer_min_byte = _validate_int_range(
        raw_section.get("steer_min_byte", 0), "car.steer_min_byte", 0, 255
    )
    steer_max_byte = _validate_int_range(
        raw_section.get("steer_max_byte", 255), "car.steer_max_byte", steer_min_byte, 255
    )
    steer_center = _validate_int_range(
        raw_section.get("steer_center", 128), "car.steer_center", steer_min_byte, steer_max_byte
    )
    steer_half_range = _validate_int_range(
        raw_section.get("steer_half_range", 64), "car.steer_half_range", 1, 127
    )

    throttle_stop = _validate_int_range(
        raw_section.get("throttle_stop", 128), "car.throttle_stop", 0, 255
    )
    throttle_deadband = _validate_int_range(
        raw_section.get("throttle_deadband", 138), "car.throttle_deadband", throttle_stop, 255
    )
    throttle_max = _validate_int_range(
        raw_section.get("throttle_max", 180), "car.throttle_max", throttle_deadband, 255
    )
    manual_speed_pct = _validate_float_range(
        raw_section.get("manual_speed_pct", 40.0), "car.manual_speed_pct", 5.0, 100.0
    )
    manual_idle_timeout_s = _validate_float_range(
        raw_section.get("manual_idle_timeout_s", 0.45),
        "car.manual_idle_timeout_s",
        0.0,
        5.0,
        low_inclusive=False,
    )

    return CarConfig(
        stream_url=stream_url,
        host=host,
        port=port,
        send_hz=send_hz,
        watchdog_timeout_s=watchdog_timeout_s,
        stream_timeout_s=stream_timeout_s,
        camera_fps=camera_fps,
        stop_burst_count=stop_burst_count,
        stop_burst_interval_s=stop_burst_interval_s,
        packet_base_hex=packet_base_hex,
        steer_invert=steer_invert,
        steer_trim=steer_trim,
        steer_center=steer_center,
        steer_half_range=steer_half_range,
        steer_min_byte=steer_min_byte,
        steer_max_byte=steer_max_byte,
        throttle_stop=throttle_stop,
        throttle_deadband=throttle_deadband,
        throttle_max=throttle_max,
        manual_speed_pct=manual_speed_pct,
        manual_idle_timeout_s=manual_idle_timeout_s,
    )


def load_config(
    override_path: str | Path | None = None,
    cli_overrides: dict[str, Any] | None = None,
    default_path: str | Path = Path("config/default.yaml"),
    perception_overrides: dict[str, Any] | None = None,
    control_overrides: dict[str, Any] | None = None,
    sim_overrides: dict[str, Any] | None = None,
    car_overrides: dict[str, Any] | None = None,
) -> PipelineConfig:
    """Load default YAML, merge optional overrides, and validate all fields upfront."""
    raw = _load_yaml_dict(Path(default_path), "default")

    if override_path is not None:
        override_data = _load_yaml_dict(Path(override_path), "override")
        raw = _deep_merge(raw, override_data)

    if cli_overrides:
        filtered = {k: v for k, v in cli_overrides.items() if v is not None}
        if filtered:
            raw = _deep_merge(raw, {"run": filtered})

    if perception_overrides:
        filtered_p = {k: v for k, v in perception_overrides.items() if v is not None}
        if filtered_p:
            raw = _deep_merge(raw, {"perception": filtered_p})

    if control_overrides:
        filtered_c = {k: v for k, v in control_overrides.items() if v is not None}
        if filtered_c:
            raw = _deep_merge(raw, {"control": filtered_c})

    if sim_overrides:
        filtered_s = {k: v for k, v in sim_overrides.items() if v is not None}
        if filtered_s:
            raw = _deep_merge(raw, {"sim": filtered_s})

    if car_overrides:
        filtered_car = {k: v for k, v in car_overrides.items() if v is not None}
        if filtered_car:
            raw = _deep_merge(raw, {"car": filtered_car})

    unknown_sections = set(raw.keys()) - ALLOWED_TOP_SECTIONS
    if unknown_sections:
        raise ConfigError(
            f"Unknown top-level config section(s): {', '.join(sorted(unknown_sections))}"
        )

    run_raw = raw.get("run")
    if not isinstance(run_raw, dict):
        raise ConfigError("Missing or invalid 'run' section in configuration")

    unknown_run_keys = set(run_raw.keys()) - ALLOWED_RUN_KEYS
    if unknown_run_keys:
        raise ConfigError(
            f"Unknown key(s) in 'run' config: {', '.join(sorted(unknown_run_keys))}"
        )

    source = run_raw.get("source", "video")
    if not isinstance(source, str) or source not in ALLOWED_SOURCES:
        raise ConfigError(
            f"Invalid config 'run.source': {source!r} (allowed: {', '.join(sorted(ALLOWED_SOURCES))})"
        )

    video_path = run_raw.get(
        "video_path", "tests/data/videos/4.mp4" if source in {"sim", "car"} else None
    )
    if not isinstance(video_path, str) or not video_path.strip():
        raise ConfigError("Invalid config 'run.video_path': must be a non-empty string")
    if source == "video" and not Path(video_path).is_file():
        raise ConfigError(f"Invalid config 'run.video_path': file not found: {video_path}")

    realtime = _validate_bool(run_raw.get("realtime", False), "run.realtime")
    record = _validate_bool(run_raw.get("record", True), "run.record")

    max_duration_raw = run_raw.get("max_duration_s", None)
    max_duration_s = (
        None
        if max_duration_raw is None
        else _validate_positive_float(max_duration_raw, "run.max_duration_s")
    )

    runs_dir = run_raw.get("runs_dir", "runs")
    if not isinstance(runs_dir, str) or not runs_dir.strip():
        raise ConfigError("Invalid config 'run.runs_dir': must be a non-empty string")

    default_fps = _validate_positive_float(run_raw.get("default_fps", 30.0), "run.default_fps")

    run_cfg = RunConfig(
        source=source,
        video_path=video_path,
        realtime=realtime,
        max_duration_s=max_duration_s,
        record=record,
        runs_dir=runs_dir,
        default_fps=default_fps,
    )
    perception_cfg = _parse_perception_config(raw.get("perception"))
    control_cfg = _parse_control_config(raw.get("control"))
    sim_cfg = _parse_sim_config(raw.get("sim"))
    car_cfg = _parse_car_config(raw.get("car"))
    extras = {
        k: copy.deepcopy(v)
        for k, v in raw.items()
        if k not in {"run", "perception", "control", "sim", "car"}
    }
    return PipelineConfig(
        run=run_cfg,
        perception=perception_cfg,
        control=control_cfg,
        sim=sim_cfg,
        car=car_cfg,
        extras=extras,
    )
