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
    assert cfg.perception.proc_width == 320
    assert cfg.perception.proc_height == 180
    assert cfg.perception.track_polarity == "auto"
    assert cfg.perception.lane_mode == "road"
    assert cfg.perception.debug_overlay is False


def test_override_deep_merge_and_extras_preserved(tmp_path: Path) -> None:
    override = tmp_path / "override.yaml"
    override.write_text(
        """
run:
  max_duration_s: 12.5
  record: false
perception:
  lane_width_m: 0.25
control:
  max_speed: 60
""".strip(),
        encoding="utf-8",
    )
    cfg = load_config(
        override_path=override,
        cli_overrides={"video_path": "data/videos/8.mp4"},
        perception_overrides={"debug_overlay": True},
    )
    assert cfg.run.video_path == "data/videos/8.mp4"
    assert cfg.run.max_duration_s == 12.5
    assert cfg.run.record is False
    assert cfg.perception.lane_width_m == 0.25
    assert cfg.perception.debug_overlay is True
    assert cfg.extras["control"] == {"max_speed": 60}
    assert cfg.to_dict()["control"] == {"max_speed": 60}
    assert cfg.to_dict()["perception"]["lane_width_m"] == 0.25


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


@pytest.mark.parametrize(
    ("yaml_body", "match"),
    [
        ("perception:\n  bogus: 1\n", "Unknown key"),
        ("perception:\n  roi_top_ratio: 0.95\n", "roi_top_ratio"),
        ("perception:\n  trapezoid_top_width: 0.9\n  trapezoid_bottom_width: 0.4\n", "trapezoid_top_width"),
        ("perception:\n  track_polarity: neon\n", "track_polarity"),
        ("perception:\n  lane_mode: diagonal\n", "lane_mode"),
        ("perception:\n  lane_width_m: -0.2\n", "lane_width_m"),
        ("perception:\n  smoothing_alpha: 0.0\n", "smoothing_alpha"),
        ("perception:\n  hold_frames: -1\n", "hold_frames"),
    ],
)
def test_invalid_perception_configs_fail_fast(tmp_path: Path, yaml_body: str, match: str) -> None:
    p = tmp_path / "bad_perc.yaml"
    p.write_text(yaml_body, encoding="utf-8")
    with pytest.raises(ConfigError, match=match):
        load_config(override_path=p)
