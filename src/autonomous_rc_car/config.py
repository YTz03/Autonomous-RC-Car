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
class PipelineConfig:
    """Top-level configuration preserving future feature sections in extras."""

    run: RunConfig
    extras: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"run": self.run.to_dict()}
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


def load_config(
    override_path: str | Path | None = None,
    cli_overrides: dict[str, Any] | None = None,
    default_path: str | Path = Path("config/default.yaml"),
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
    extras = {k: copy.deepcopy(v) for k, v in raw.items() if k != "run"}
    return PipelineConfig(run=run_cfg, extras=extras)
