"""Session-only validated configuration store with explicit atomic YAML persistence."""

from __future__ import annotations

import copy
import os
from pathlib import Path
import tempfile
import threading
from typing import Any

import yaml

from autonomous_rc_car.core_pipeline.config import PipelineConfig, _deep_merge, load_config


def _set_nested(mapping: dict[str, Any], dotted_key: str, value: Any) -> None:
    section, key = dotted_key.split(".", 1)
    sec = mapping.setdefault(section, {})
    if not isinstance(sec, dict):
        sec = {}
        mapping[section] = sec
    sec[key] = value


class ConfigStore:
    """Thread-safe session-only config overrides with explicit Save/Reset to YAML."""

    def __init__(self, default_path: Path | str = Path("config/default.yaml")) -> None:
        self._default_path = Path(default_path)
        self._lock = threading.Lock()
        self._overrides: dict[str, dict[str, Any]] = {}

    def load_effective(
        self,
        *,
        cli_overrides: dict[str, Any] | None = None,
        perception_overrides: dict[str, Any] | None = None,
        control_overrides: dict[str, Any] | None = None,
        sim_overrides: dict[str, Any] | None = None,
        car_overrides: dict[str, Any] | None = None,
        require_video_exists: bool = False,
    ) -> PipelineConfig:
        """Return validated PipelineConfig with current session overrides + optional run overrides."""
        with self._lock:
            ov = copy.deepcopy(self._overrides)
        r_ov = _deep_merge(ov.get("run", {}), cli_overrides or {})
        p_ov = _deep_merge(ov.get("perception", {}), perception_overrides or {})
        c_ov = _deep_merge(ov.get("control", {}), control_overrides or {})
        s_ov = _deep_merge(ov.get("sim", {}), sim_overrides or {})
        car_ov = _deep_merge(ov.get("car", {}), car_overrides or {})
        return load_config(
            default_path=self._default_path,
            cli_overrides=r_ov or None,
            perception_overrides=p_ov or None,
            control_overrides=c_ov or None,
            sim_overrides=s_ov or None,
            car_overrides=car_ov or None,
            require_video_exists=require_video_exists,
        )

    def get_tunable_dict(self) -> dict[str, Any]:
        """Return the UI-tunable configuration values and dirty flag."""
        cfg = self.load_effective()
        with self._lock:
            dirty = bool(self._overrides)
        return {
            "control": {
                "max_speed": cfg.control.max_speed,
                "min_speed": cfg.control.min_speed,
                "k_offset": cfg.control.k_offset,
                "k_heading": cfg.control.k_heading,
                "steer_smoothing": cfg.control.steer_smoothing,
            },
            "perception": {
                "debug_overlay": cfg.perception.debug_overlay,
            },
            "run": {
                "record": cfg.run.record,
            },
            "car": {
                "steer_trim": cfg.car.steer_trim,
                "manual_speed_pct": cfg.car.manual_speed_pct,
            },
            "dirty": dirty,
        }

    def update_session(self, updates: dict[str, Any]) -> PipelineConfig:
        """Validate and apply session-only overrides (leaves YAML untouched)."""
        if not isinstance(updates, dict):
            raise ValueError("Config updates must be a JSON object")

        with self._lock:
            candidate = copy.deepcopy(self._overrides)
            for key, val in updates.items():
                if "." in key:
                    _set_nested(candidate, key, val)
                elif isinstance(val, dict) and key in {"run", "perception", "control", "sim", "car"}:
                    sec = candidate.setdefault(key, {})
                    sec.update(val)
                else:
                    raise ValueError(f"Unsupported config update key: {key!r}")

            cfg = load_config(
                default_path=self._default_path,
                cli_overrides=candidate.get("run") or None,
                perception_overrides=candidate.get("perception") or None,
                control_overrides=candidate.get("control") or None,
                sim_overrides=candidate.get("sim") or None,
                car_overrides=candidate.get("car") or None,
                require_video_exists=False,
            )
            self._overrides = candidate
            return cfg

    def save_to_yaml(self) -> Path:
        """Atomically persist validated session overrides into config/default.yaml."""
        with self._lock:
            cfg = load_config(
                default_path=self._default_path,
                cli_overrides=self._overrides.get("run") or None,
                perception_overrides=self._overrides.get("perception") or None,
                control_overrides=self._overrides.get("control") or None,
                sim_overrides=self._overrides.get("sim") or None,
                car_overrides=self._overrides.get("car") or None,
                require_video_exists=False,
            )
            raw_disk = yaml.safe_load(self._default_path.read_text(encoding="utf-8")) or {}
            merged = _deep_merge(raw_disk, self._overrides)
            # Ensure serialized values match validated types
            if "car" in merged and isinstance(merged["car"], dict):
                merged["car"]["steer_trim"] = int(cfg.car.steer_trim)
                merged["car"]["manual_speed_pct"] = float(cfg.car.manual_speed_pct)

            text = yaml.safe_dump(merged, sort_keys=False, default_flow_style=False)
            self._default_path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(
                prefix=".default_", suffix=".yaml.tmp", dir=str(self._default_path.parent)
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    fh.write(text)
                os.replace(tmp_name, self._default_path)
            except Exception:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
                raise

            self._overrides = {}
            return self._default_path

    def reset_session(self) -> PipelineConfig:
        """Discard session-only overrides and reload from config/default.yaml."""
        with self._lock:
            self._overrides = {}
            return load_config(default_path=self._default_path, require_video_exists=False)
