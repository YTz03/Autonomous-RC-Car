"""End-to-end Gate 2b closed-loop simulation integration tests."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import cv2
import pytest

from autonomous_rc_car.cli import main
from autonomous_rc_car.core_pipeline.config import ControlConfig, PerceptionConfig, SimConfig
from autonomous_rc_car.core_pipeline.pipeline import Pipeline
from autonomous_rc_car.core_pipeline.recorder import RunRecorder, make_unique_run_dir
from autonomous_rc_car.driving_controller.controller import DrivingController
from autonomous_rc_car.fpv_simulator.simulator import FpvSimulator
from autonomous_rc_car.lane_perception.detector import LaneDetector
from autonomous_rc_car.lane_perception.overlay import LaneOverlayRenderer


@pytest.mark.parametrize("track_name", ["oval", "s_curve", "hairpin"])
def test_gate2b_closed_loop_autonomous_laps_across_tracks(
    tmp_path: Path, track_name: str
) -> None:
    sim_cfg = SimConfig(track=track_name, style="dark_on_light", realism=True, seed=42, max_duration_s=35.0)
    sim = FpvSimulator(sim_cfg)
    det = LaneDetector(PerceptionConfig())
    ctrl = DrivingController(ControlConfig())
    ovl = LaneOverlayRenderer(debug_overlay=False, show_controls=True)

    run_dir = make_unique_run_dir(tmp_path, f"sim_{track_name}")
    recorder = RunRecorder(
        run_dir=run_dir,
        fps=sim.fps,
        size=sim.size,
        config_snapshot=sim_cfg.to_dict(),
        extra_meta_provider=lambda: {"race_telemetry": sim.telemetry().to_dict()},
    )

    summary = Pipeline(
        source=sim,
        sink=sim,
        perception=det,
        control=ctrl,
        overlay=ovl,
        recorder=recorder,
        max_duration_s=sim_cfg.max_duration_s,
    ).run()

    tel = sim.telemetry()
    assert summary.mean_fps >= 30.0
    assert tel.laps_completed >= 1, f"{track_name} failed to complete a lap: {tel}"
    assert tel.lap_times_s[0] < 60.0
    assert tel.passed_min_goal is True, f"{track_name} Gate 2b failed: {tel}"

    with (run_dir / "log.csv").open("r", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    assert len(rows) == summary.frames + 1

    cap = cv2.VideoCapture(str(run_dir / "overlay.mp4"))
    assert int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) == summary.frames
    cap.release()

    meta = json.loads((run_dir / "meta.json").read_text(encoding="utf-8"))
    assert meta["race_telemetry"]["laps_completed"] == tel.laps_completed


def test_cli_source_sim_deterministic_and_no_record(tmp_path: Path, capsys) -> None:
    runs_dir = tmp_path / "runs"

    rc1 = main(
        [
            "--source",
            "sim",
            "--track",
            "oval",
            "--seed",
            "99",
            "--max-duration",
            "2.0",
            "--runs-dir",
            str(runs_dir),
        ]
    )
    assert rc1 == 0
    out1 = capsys.readouterr().out
    assert "race_telemetry:" in out1

    rc2 = main(
        [
            "--source",
            "sim",
            "--track",
            "oval",
            "--seed",
            "99",
            "--max-duration",
            "2.0",
            "--runs-dir",
            str(runs_dir),
        ]
    )
    assert rc2 == 0
    dirs = sorted(p for p in runs_dir.iterdir() if p.is_dir())
    assert len(dirs) == 2

    csv1 = (dirs[0] / "log.csv").read_text(encoding="utf-8")
    csv2 = (dirs[1] / "log.csv").read_text(encoding="utf-8")
    assert csv1 == csv2

    meta1 = json.loads((dirs[0] / "meta.json").read_text(encoding="utf-8"))
    assert "race_telemetry" in meta1

    # --no-record creates no extra directory
    rc_nr = main(
        [
            "--source",
            "sim",
            "--track",
            "hairpin",
            "--no-realism",
            "--max-duration",
            "0.5",
            "--no-record",
            "--runs-dir",
            str(runs_dir),
        ]
    )
    assert rc_nr == 0
    assert len([p for p in runs_dir.iterdir() if p.is_dir()]) == 2

    # Invalid track fails fast
    rc_bad = main(["--source", "sim", "--track", "unknown_track"])
    assert rc_bad != 0
