"""Unit tests for external YAML config loading, merging, and validation."""

from __future__ import annotations

from pathlib import Path

import pytest

from autonomous_rc_car.core_pipeline.config import TRAINED_LIMITS, ConfigError, ControlConfig, RunConfig, load_config


def test_load_default_config() -> None:
    # the owner changes config/default.yaml (and 'accept' does): only check that it is valid
    cfg = load_config()
    assert cfg.run.source == "video"
    assert cfg.run.video_path == "tests/data/videos/4.mp4"
    assert cfg.run.max_duration_s is None
    assert cfg.run.default_fps > 0
    assert cfg.perception.lane_width_m == 0.30
    assert cfg.perception.debug_overlay is False
    assert cfg.control.max_steer_rate_per_s == 220.0
    assert cfg.sim.track == "white"
    assert cfg.sim.realism is True
    assert cfg.car.steer_trim == -21
    assert cfg.car.manual_idle_timeout_s == 0.45
    assert cfg.car.port == 23458
    assert cfg.car.camera_fps == 25.0
    # the values in the code, used when the file does not say
    assert RunConfig().record is True
    assert ControlConfig().max_speed == 70.0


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
    cfg = load_config(
        override_path=override,
        cli_overrides={"video_path": "tests/data/videos/4.mp4"},
        perception_overrides={"debug_overlay": True},
        control_overrides={"max_accel_rate_per_s": 90.0},
        sim_overrides={"seed": 7},
        car_overrides={"steer_trim": -10},
    )
    assert cfg.run.video_path == "tests/data/videos/4.mp4"
    assert cfg.run.max_duration_s == 12.5
    assert cfg.run.record is False
    assert cfg.perception.lane_width_m == 0.25
    assert cfg.perception.debug_overlay is True
    assert cfg.control.max_speed == 60.0
    assert cfg.control.max_accel_rate_per_s == 90.0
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


def test_car_camera_fps_override_and_range(tmp_path: Path) -> None:
    assert load_config(car_overrides={"camera_fps": 20}).car.to_dict()["camera_fps"] == 20.0
    for bad in (0, 500):
        with pytest.raises(ConfigError, match="camera_fps"):
            load_config(car_overrides={"camera_fps": bad})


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
    missing_vid.write_text("run:\n  video_path: tests/data/videos/does_not_exist.mp4\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="video_path"):
        load_config(override_path=missing_vid)


@pytest.mark.parametrize(
    ("yaml_body", "match"),
    [
        ("perception:\n  bogus: 1\n", "Unknown key"),
        ("perception:\n  proc_width: 320\n", "Unknown key"),
        ("perception:\n  lane_width_m: -0.2\n", "lane_width_m"),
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
        ("control:\n  min_speed: 25\n", "Unknown key"),
        ("control:\n  max_speed: 120\n", "max_speed"),
        ("control:\n  min_confidence: 0.8\n  caution_confidence: 0.5\n", "min_confidence"),
        ("control:\n  k_offset: 3.0\n", "Unknown key"),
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
        ("sim:\n  width: 100\n", "sim.width"),
        ("sim:\n  fps: 0\n", "sim.fps"),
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


# data-model.md section 1 of specs/007: default, lowest and highest value of each driving number
DRIVING_SETTINGS = {
    "straight_speed": (6.0, 4.0, 16.0),
    "corner_speed": (2.1, 1.4, 3.4),
    "line_distance": (0.30, 0.15, 0.42),
    "line_weight": (12.0, 4.0, 40.0),
    "full_speed_room": (0.14, 0.06, 0.30),
    "corner_ease": (1.25, 0.8, 2.2),
    "brake_distance": (1.6, 1.0, 3.0),
}


def test_driving_setting_defaults_and_limits() -> None:
    for name, (default, low, high) in DRIVING_SETTINGS.items():
        assert getattr(ControlConfig(), name) == default
        assert ControlConfig().to_dict()[name] == default
        assert TRAINED_LIMITS[name] == (low, high)
    assert TRAINED_LIMITS == {"max_speed": (20.0, 100.0)} | {k: v[1:] for k, v in DRIVING_SETTINGS.items()}
    # the training limits do not narrow what a run may use
    assert load_config(control_overrides={"max_speed": 0}).control.max_speed == 0.0


@pytest.mark.parametrize("name", DRIVING_SETTINGS)
def test_driving_setting_is_taken_inside_its_limits_only(name: str) -> None:
    default, low, high = DRIVING_SETTINGS[name]
    for value in (low, high):
        assert getattr(load_config(control_overrides={name: value}).control, name) == value
    for bad in (low - 0.01, high + 0.01, "fast", True, float("nan")):
        with pytest.raises(ConfigError, match=name):
            load_config(control_overrides={name: bad})
    # a misspelled name is refused
    with pytest.raises(ConfigError, match="Unknown key"):
        load_config(control_overrides={f"{name}_x": default})
