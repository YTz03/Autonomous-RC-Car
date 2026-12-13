"""Unit tests for external YAML config loading, merging, and validation."""

from __future__ import annotations

from pathlib import Path

import pytest

from autonomous_rc_car.config import ConfigError, load_config


def test_load_default_config() -> None:
    cfg = load_config()
    assert cfg.run.source == "video"
    assert cfg.run.video_path == "data/videos/4.mp4"
    assert cfg.run.record is True
    assert cfg.run.max_duration_s is None
    assert cfg.run.default_fps == 30.0


def test_override_deep_merge_and_extras_preserved(tmp_path: Path) -> None:
    override = tmp_path / "override.yaml"
    override.write_text(
        """
run:
  max_duration_s: 12.5
  record: false
perception:
  lane_width_m: 0.25
""".strip(),
        encoding="utf-8",
    )
    cfg = load_config(override_path=override, cli_overrides={"video_path": "data/videos/8.mp4"})
    assert cfg.run.video_path == "data/videos/8.mp4"
    assert cfg.run.max_duration_s == 12.5
    assert cfg.run.record is False
    assert cfg.extras["perception"] == {"lane_width_m": 0.25}
    assert cfg.to_dict()["perception"] == {"lane_width_m": 0.25}


def test_invalid_configs_fail_fast(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="not found"):
        load_config(override_path=tmp_path / "missing.yaml")

    bad_yaml = tmp_path / "bad.yaml"
    bad_yaml.write_text("run: [unclosed", encoding="utf-8")
    with pytest.raises(ConfigError, match="Malformed YAML"):
        load_config(override_path=bad_yaml)

    unknown_key = tmp_path / "unknown_key.yaml"
    unknown_key.write_text("run:\n  bogus_flag: true\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="Unknown key"):
        load_config(override_path=unknown_key)

    neg_duration = tmp_path / "neg_dur.yaml"
    neg_duration.write_text("run:\n  max_duration_s: -5\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="max_duration_s"):
        load_config(override_path=neg_duration)

    bad_fps = tmp_path / "bad_fps.yaml"
    bad_fps.write_text("run:\n  default_fps: 0\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="default_fps"):
        load_config(override_path=bad_fps)

    missing_vid = tmp_path / "missing_vid.yaml"
    missing_vid.write_text("run:\n  video_path: data/videos/does_not_exist.mp4\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="video_path"):
        load_config(override_path=missing_vid)
