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
ALLOWED_SOURCES = frozenset({"video"})
ALLOWED_PERCEPTION_KEYS = frozenset(
    {
        "proc_width",
        "proc_height",
        "roi_top_ratio",
        "trapezoid_top_width",
        "trapezoid_bottom_width",
        "track_polarity",
        "lane_mode",
        "lane_width_m",
        "contrast_threshold",
        "smoothing_alpha",
        "hold_frames",
        "debug_overlay",
    }
)
ALLOWED_TRACK_POLARITIES = frozenset({"auto", "dark_on_light", "light_on_dark"})
ALLOWED_LANE_MODES = frozenset({"road", "right_lane", "left_lane"})


class ConfigError(ValueError):
    """Raised when configuration loading or validation fails."""


@dataclass(frozen=True)
class RunConfig:
    """Validated runtime settings for pipeline execution."""

    source: str = "video"
    video_path: str = "data/videos/4.mp4"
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
    """Validated settings for color-agnostic lane perception and overlay."""

    proc_width: int = 320
    proc_height: int = 180
    roi_top_ratio: float = 0.55
    trapezoid_top_width: float = 0.45
    trapezoid_bottom_width: float = 1.0
    track_polarity: str = "auto"
    lane_mode: str = "road"
    lane_width_m: float = 0.30
    contrast_threshold: float = 25.0
    smoothing_alpha: float = 0.45
    hold_frames: int = 8
    debug_overlay: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "proc_width": self.proc_width,
            "proc_height": self.proc_height,
            "roi_top_ratio": self.roi_top_ratio,
            "trapezoid_top_width": self.trapezoid_top_width,
            "trapezoid_bottom_width": self.trapezoid_bottom_width,
            "track_polarity": self.track_polarity,
            "lane_mode": self.lane_mode,
            "lane_width_m": self.lane_width_m,
            "contrast_threshold": self.contrast_threshold,
            "smoothing_alpha": self.smoothing_alpha,
            "hold_frames": self.hold_frames,
            "debug_overlay": self.debug_overlay,
        }


@dataclass(frozen=True)
class PipelineConfig:
    """Top-level configuration preserving future feature sections in extras."""

    run: RunConfig
    perception: PerceptionConfig = field(default_factory=PerceptionConfig)
    extras: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "run": self.run.to_dict(),
            "perception": self.perception.to_dict(),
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

    proc_width = _validate_int_min(raw_section.get("proc_width", 320), "perception.proc_width", 64)
    proc_height = _validate_int_min(
        raw_section.get("proc_height", 180), "perception.proc_height", 48
    )
    roi_top_ratio = _validate_float_range(
        raw_section.get("roi_top_ratio", 0.55),
        "perception.roi_top_ratio",
        0.1,
        0.9,
        high_inclusive=False,
    )
    trapezoid_top_width = _validate_float_range(
        raw_section.get("trapezoid_top_width", 0.45),
        "perception.trapezoid_top_width",
        0.1,
        1.0,
    )
    trapezoid_bottom_width = _validate_float_range(
        raw_section.get("trapezoid_bottom_width", 1.0),
        "perception.trapezoid_bottom_width",
        0.2,
        1.0,
    )
    if trapezoid_top_width > trapezoid_bottom_width:
        raise ConfigError(
            "Invalid config 'perception.trapezoid_top_width': must be <= trapezoid_bottom_width"
        )

    track_polarity = raw_section.get("track_polarity", "auto")
    if not isinstance(track_polarity, str) or track_polarity not in ALLOWED_TRACK_POLARITIES:
        raise ConfigError(
            f"Invalid config 'perception.track_polarity': {track_polarity!r}"
        )

    lane_mode = raw_section.get("lane_mode", "road")
    if not isinstance(lane_mode, str) or lane_mode not in ALLOWED_LANE_MODES:
        raise ConfigError(f"Invalid config 'perception.lane_mode': {lane_mode!r}")

    lane_width_m = _validate_positive_float(
        raw_section.get("lane_width_m", 0.30), "perception.lane_width_m"
    )
    contrast_threshold = _validate_positive_float(
        raw_section.get("contrast_threshold", 25.0), "perception.contrast_threshold"
    )
    smoothing_alpha = _validate_float_range(
        raw_section.get("smoothing_alpha", 0.45),
        "perception.smoothing_alpha",
        0.0,
        1.0,
        low_inclusive=False,
    )
    hold_frames = _validate_int_min(raw_section.get("hold_frames", 8), "perception.hold_frames", 0)
    debug_overlay = _validate_bool(
        raw_section.get("debug_overlay", False), "perception.debug_overlay"
    )

    return PerceptionConfig(
        proc_width=proc_width,
        proc_height=proc_height,
        roi_top_ratio=roi_top_ratio,
        trapezoid_top_width=trapezoid_top_width,
        trapezoid_bottom_width=trapezoid_bottom_width,
        track_polarity=track_polarity,
        lane_mode=lane_mode,
        lane_width_m=lane_width_m,
        contrast_threshold=contrast_threshold,
        smoothing_alpha=smoothing_alpha,
        hold_frames=hold_frames,
        debug_overlay=debug_overlay,
    )


def load_config(
    override_path: str | Path | None = None,
    cli_overrides: dict[str, Any] | None = None,
    default_path: str | Path = Path("config/default.yaml"),
    perception_overrides: dict[str, Any] | None = None,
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

    video_path = run_raw.get("video_path")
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
    extras = {k: copy.deepcopy(v) for k, v in raw.items() if k not in {"run", "perception"}}
    return PipelineConfig(run=run_cfg, perception=perception_cfg, extras=extras)
