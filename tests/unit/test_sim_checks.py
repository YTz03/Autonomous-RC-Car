"""A simulator run stands on its own, repeats exactly, and uses the real car's parts and settings."""

from __future__ import annotations

import time
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np

from autonomous_rc_car.core_pipeline.config import load_config
from autonomous_rc_car.core_pipeline.pipeline import Pipeline
from autonomous_rc_car.driving_controller import DrivingController, vehicle_for
from autonomous_rc_car.fpv_simulator import make_simulator
from autonomous_rc_car.lane_perception import detector_for
from autonomous_rc_car.web_app import session as session_module
from autonomous_rc_car.web_app.config_store import ConfigStore
from autonomous_rc_car.web_app.runs_store import RunsStore

CONFIG = Path(__file__).resolve().parents[2] / "config" / "default.yaml"


def _drive(seed: int) -> tuple[list[tuple[float, float]], int]:
    cfg = load_config(default_path=CONFIG, cli_overrides={"source": "sim"})
    sim = make_simulator(replace(cfg.sim, seed=seed, max_duration_s=5.0), cfg.car)
    commands: list[tuple[float, float]] = []
    Pipeline(
        source=sim,
        sink=sim,
        perception=detector_for(sim.detector_source, cfg.perception, cfg.sim),
        control=DrivingController(cfg.control, vehicle_for(sim.detector_source, cfg)),
        frame_callback=lambda _vis, _frame, _seen, cmd: commands.append((cmd.wheel, cmd.speed)),
    ).run()
    return commands, sim.telemetry().laps_completed


def test_the_app_drives_without_any_recording_or_earlier_run(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)  # neither data/ nor runs/ is here
    manager = session_module.SessionManager(
        config_store=ConfigStore(default_path=CONFIG), runs_store=RunsStore(runs_dir=tmp_path / "out")
    )
    manager.start_autonomous({"source": "sim", "record": False, "max_duration_s": 3.0})
    deadline = time.monotonic() + 30.0
    while manager.snapshot()["mode"] == "AUTONOMOUS":
        assert time.monotonic() < deadline
        time.sleep(0.05)
    end = manager.snapshot()
    assert end["error"] is None
    assert end["frames"] > 20
    assert not (tmp_path / "data").exists()


def test_the_same_seed_gives_the_same_commands_and_laps() -> None:
    first, again, other = _drive(seed=4), _drive(seed=4), _drive(seed=5)
    assert first == again
    assert first[0] != other[0]


class _StillCamera:
    name, fps, size = "car", 25.0, (640, 360)

    def read(self):
        return None

    def close(self) -> None:
        pass


def test_the_app_builds_the_same_detection_and_control_for_the_simulator_and_the_car(tmp_path, monkeypatch) -> None:
    built = []

    class _Keep(Pipeline):
        def __init__(self, **kwargs) -> None:
            built.append((kwargs["perception"], kwargs["control"]))
            super().__init__(**kwargs)

        def run(self, stop_event=None):
            return None

    monkeypatch.setattr(session_module, "Pipeline", _Keep)
    manager = session_module.SessionManager(
        config_store=ConfigStore(default_path=CONFIG),
        runs_store=RunsStore(runs_dir=tmp_path),
        camera_factory=lambda _car, _fps: _StillCamera(),
    )
    for source in ("sim", "car"):
        manager.start_autonomous({"source": source, "record": False, "dry_run": True})
        manager.stop()
    (sim_seen, sim_control), (car_seen, car_control) = built
    assert type(sim_seen) is type(car_seen)
    assert type(sim_control) is type(car_control)
    assert asdict(sim_control.cfg) == asdict(car_control.cfg)
    for name, value in asdict(sim_control.racing.vehicle).items():
        assert np.array_equal(value, asdict(car_control.racing.vehicle)[name]), name
    assert getattr(sim_seen, "cfg", None) == getattr(car_seen, "cfg", None)
