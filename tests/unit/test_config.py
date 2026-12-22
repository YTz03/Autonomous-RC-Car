"""Unit tests for external YAML config loading, merging, and validation."""

from __future__ import annotations

from pathlib import Path

import pytest

from autonomous_rc_car.core_pipeline.config import ConfigError, load_config


def test_load_default_config() -> None:
    cfg = load_config()
    assert cfg.run.source == "sim"
    assert cfg.run.video_path is None
    assert cfg.run.record is True
    assert cfg.run.max_duration_s is None
    assert cfg.run.default_fps == 30.0
    assert cfg.perception.proc_width == 320
    assert cfg.perception.proc_height == 180
    assert cfg.perception.roi_top_ratio == 0.58
    assert cfg.perception.trapezoid_top_width == 0.26
    assert cfg.perception.track_polarity == "auto"
    assert cfg.perception.lane_mode == "road"
    assert cfg.perception.debug_overlay is False
    assert cfg.control.max_speed == 100.0
    assert cfg.control.min_speed == 18.0
    assert cfg.control.k_offset == 3.5
    assert cfg.sim.track == "oval"
    assert cfg.sim.style == "dark_on_light"
    assert cfg.sim.realism is True
    assert cfg.car.steer_trim == -21
    assert cfg.car.steer_half_range == 105
    assert cfg.car.manual_idle_timeout_s == 0.45
    assert cfg.car.port == 23458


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
sim:
  fps: 30
car:
  port: 23500
app:
  port: 8000
""".strip(),
        encoding="utf-8",
    )
    sample_vid = tmp_path / "sample.mp4"
    sample_vid.write_bytes(b"")
    cfg = load_config(
        override_path=override,
        cli_overrides={"source": "video", "video_path": str(sample_vid)},
        perception_overrides={"debug_overlay": True},
        control_overrides={"min_speed": 20.0},
        sim_overrides={"seed": 7},
        car_overrides={"steer_trim": -10},
    )
    assert cfg.run.source == "video"
    assert cfg.run.video_path == str(sample_vid)
    assert cfg.run.max_duration_s == 12.5
    assert cfg.run.record is False
    assert cfg.perception.lane_width_m == 0.25
    assert cfg.perception.debug_overlay is True
    assert cfg.control.max_speed == 60.0
    assert cfg.control.min_speed == 20.0
    assert cfg.sim.fps == 30.0
    assert cfg.sim.seed == 7
    assert cfg.car.port == 23500
    assert cfg.car.steer_trim == -10
    assert cfg.extras["app"] == {"port": 8000}
    assert cfg.to_dict()["app"] == {"port": 8000}
    assert cfg.to_dict()["car"]["port"] == 23500
    assert cfg.to_dict()["sim"]["fps"] == 30.0
    assert cfg.to_dict()["control"]["max_speed"] == 60.0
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
    missing_vid.write_text(
        "run:\n  source: video\n  video_path: data/videos/does_not_exist.mp4\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="video_path"):
        load_config(override_path=missing_vid)

    # require_video_exists=False allows loading even when video_path does not exist
    relaxed = load_config(override_path=missing_vid, require_video_exists=False)
    assert relaxed.run.source == "video"
    assert relaxed.run.video_path == "data/videos/does_not_exist.mp4"

    null_vid = tmp_path / "null_vid.yaml"
    null_vid.write_text("run:\n  source: video\n  video_path: null\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="video_path"):
        load_config(override_path=null_vid)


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


@pytest.mark.parametrize(
    ("yaml_body", "match"),
    [
        ("control:\n  bogus: 1\n", "Unknown key"),
        ("control:\n  min_speed: 80\n  max_speed: 50\n", "min_speed"),
        ("control:\n  max_speed: 120\n", "max_speed"),
        ("control:\n  min_confidence: 0.8\n  caution_confidence: 0.5\n", "min_confidence"),
        ("control:\n  k_offset: -1\n", "k_offset"),
        ("control:\n  steer_smoothing: 0.0\n", "steer_smoothing"),
        ("control:\n  max_steer_rate_per_s: 0\n", "max_steer_rate_per_s"),
    ],
)
def test_invalid_control_configs_fail_fast(tmp_path: Path, yaml_body: str, match: str) -> None:
    p = tmp_path / "bad_ctrl.yaml"
    p.write_text(yaml_body, encoding="utf-8")
    with pytest.raises(ConfigError, match=match):
        load_config(override_path=p)


@pytest.mark.parametrize(
    ("yaml_body", "match"),
    [
        ("sim:\n  bogus: 1\n", "Unknown key"),
        ("sim:\n  track: figure8\n", "sim.track"),
        ("sim:\n  style: neon\n", "sim.style"),
        ("sim:\n  custom_mat_path: /tmp/does_not_exist_mat.png\n", "custom_mat_path"),
        ("sim:\n  width: 100\n", "sim.width"),
        ("sim:\n  fps: 0\n", "sim.fps"),
        ("sim:\n  latency_s: -0.1\n", "sim.latency_s"),
        ("sim:\n  seed: -1\n", "sim.seed"),
    ],
)
def test_invalid_sim_configs_fail_fast(tmp_path: Path, yaml_body: str, match: str) -> None:
    p = tmp_path / "bad_sim.yaml"
    p.write_text(yaml_body, encoding="utf-8")
    with pytest.raises(ConfigError, match=match):
        load_config(override_path=p)


@pytest.mark.parametrize(
    ("yaml_body", "match"),
    [
        ("car:\n  bogus: 1\n", "Unknown key"),
        ("car:\n  port: 70000\n", "car.port"),
        ("car:\n  send_hz: 0\n", "car.send_hz"),
        ("car:\n  packet_base_hex: 'ca 47'\n", "car.packet_base_hex"),
        ("car:\n  packet_base_hex: 'zz zz'\n", "car.packet_base_hex"),
        ("car:\n  steer_min_byte: 200\n  steer_max_byte: 100\n", "car.steer_max_byte"),
        ("car:\n  throttle_deadband: 190\n  throttle_max: 180\n", "car.throttle_max"),
        ("car:\n  manual_speed_pct: 2.0\n", "car.manual_speed_pct"),
    ],
)
def test_invalid_car_configs_fail_fast(tmp_path: Path, yaml_body: str, match: str) -> None:
    p = tmp_path / "bad_car.yaml"
    p.write_text(yaml_body, encoding="utf-8")
    with pytest.raises(ConfigError, match=match):
        load_config(override_path=p)
