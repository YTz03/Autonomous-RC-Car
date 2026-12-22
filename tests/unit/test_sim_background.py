"""Tests for the real-world simulator backgrounds built from the real car footage."""

from __future__ import annotations

import numpy as np
import pytest

from autonomous_rc_car.core_pipeline.config import ConfigError, SimConfig
from autonomous_rc_car.core_pipeline.contracts import DrivingCommand
from autonomous_rc_car.fpv_simulator.backgrounds import ASSET_DIR, WALL_PLATE, floor_texture, wall_backdrop
from autonomous_rc_car.fpv_simulator.simulator import FpvSimulator


def test_default_background_is_real() -> None:
    assert SimConfig().background == "real"


def test_wall_and_floor_assets_are_shipped() -> None:
    assert (ASSET_DIR / WALL_PLATE).is_file()
    assert (ASSET_DIR / "wood_floor.jpg").is_file()


def test_wall_backdrop_matches_camera_size() -> None:
    img = wall_backdrop(640, 360)
    assert img.shape == (360, 640, 3)
    assert img.dtype == np.uint8


def test_floor_texture_covers_canvas_and_is_not_flat() -> None:
    tex = floor_texture((300, 450), 260.0)
    assert tex.shape == (300, 450, 3)
    assert tex.dtype == np.uint8
    assert float(tex.std()) > 5.0


def test_invalid_background_is_rejected_by_config_loader(tmp_path) -> None:
    from autonomous_rc_car.core_pipeline.config import load_config

    cfg_path = tmp_path / "cfg.yaml"
    cfg_path.write_text('sim:\n  background: "photo_of_the_moon"\n', encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(cfg_path)


def test_real_and_synthetic_backgrounds_render_differently_above_horizon() -> None:
    real = FpvSimulator(SimConfig(background="real", realism=False))
    synth = FpvSimulator(SimConfig(background="synthetic", realism=False))
    fr_real = real.read().image
    fr_synth = synth.read().image
    top = slice(0, 100)
    assert not np.array_equal(fr_real[top], fr_synth[top])
    real.close()
    synth.close()


def test_real_background_simulation_runs_closed_loop() -> None:
    sim = FpvSimulator(SimConfig(track="oval", background="real", max_duration_s=1.0))
    frames = 0
    while (fr := sim.read()) is not None and frames < 20:
        assert fr.image.shape == (360, 640, 3)
        sim.send(DrivingCommand(wheel=50.0, speed=40.0, state="DRIVING"))
        frames += 1
    sim.close()
    assert frames == 20
