"""End-to-end Gate 2a integration tests on real FPV videos 4.mp4 and 8.mp4."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from autonomous_rc_car.cli import main
from autonomous_rc_car.core_pipeline.config import ControlConfig, PerceptionConfig
from autonomous_rc_car.core_pipeline.contracts import NullCommandSink
from autonomous_rc_car.core_pipeline.pipeline import Pipeline
from autonomous_rc_car.core_pipeline.recorder import RunRecorder, make_unique_run_dir
from autonomous_rc_car.core_pipeline.sources import VideoFileSource
from autonomous_rc_car.driving_controller.controller import DrivingController
from autonomous_rc_car.lane_perception.detector import LaneDetector
from autonomous_rc_car.lane_perception.overlay import LaneOverlayRenderer


@pytest.mark.parametrize(
    ("video_path", "expected_frames", "drive_end_frame"),
    [
        ("data/videos/4.mp4", 818, 675),
        ("data/videos/8.mp4", 1455, 1455),
    ],
)
def test_gate2a_real_videos_controls_smoothness_and_parity(
    tmp_path: Path, video_path: str, expected_frames: int, drive_end_frame: int
) -> None:
    source = VideoFileSource(video_path, realtime=False)
    detector = LaneDetector(PerceptionConfig())
    controller = DrivingController(ControlConfig())
    overlay = LaneOverlayRenderer(debug_overlay=False, show_controls=True)
    sink = NullCommandSink()
    run_dir = make_unique_run_dir(tmp_path, source.name)
    recorder = RunRecorder(run_dir=run_dir, fps=source.fps, size=source.size, config_snapshot={})

    summary = Pipeline(
        source=source,
        sink=sink,
        perception=detector,
        control=controller,
        overlay=overlay,
        recorder=recorder,
    ).run()

    assert summary.frames == expected_frames
    assert summary.mean_fps >= 30.0

    with (run_dir / "log.csv").open("r", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    assert len(rows) == expected_frames + 1

    wheels = np.array([float(r[2]) for r in rows[1:]], dtype=np.float64)
    speeds = np.array([float(r[3]) for r in rows[1:]], dtype=np.float64)
    assert np.all((wheels >= 0.0) & (wheels <= 100.0))
    assert np.all((speeds >= 0.0) & (speeds <= 100.0))

    drv_w = wheels[:drive_end_frame]
    drv_s = speeds[:drive_end_frame]
    d1_w = np.abs(np.diff(drv_w))
    d2_w = np.abs(drv_w[2:] - 2.0 * drv_w[1:-1] + drv_w[:-2])
    assert float(np.median(d1_w)) <= 4.0
    assert float(np.mean(d2_w)) <= 5.0
    assert float(drv_s.max() - drv_s.min()) >= 10.0

    cap = cv2.VideoCapture(str(run_dir / "overlay.mp4"))
    assert int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) == expected_frames
    cap.set(cv2.CAP_PROP_POS_FRAMES, expected_frames // 2)
    ok, frame = cap.read()
    cap.release()
    assert ok
    yellowish = (frame[:, :, 0] < 80) & (frame[:, :, 1] > 180) & (frame[:, :, 2] > 180)
    assert yellowish.sum() > 20
    top_left_white = (
        (frame[:100, :220, 0] > 200) & (frame[:100, :220, 1] > 200) & (frame[:100, :220, 2] > 200)
    )
    assert top_left_white.sum() > 20


def test_cli_control_override_records_meta_and_respects_max_speed(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    override = tmp_path / "ctrl_override.yaml"
    override.write_text("control:\n  max_speed: 55.0\n", encoding="utf-8")

    rc = main(
        [
            "--config",
            str(override),
            "--video",
            "data/videos/4.mp4",
            "--max-duration",
            "0.5",
            "--runs-dir",
            str(runs_dir),
        ]
    )
    assert rc == 0
    created = [p for p in runs_dir.iterdir() if p.is_dir()]
    assert len(created) == 1
    meta = json.loads((created[0] / "meta.json").read_text(encoding="utf-8"))
    assert meta["config"]["control"]["max_speed"] == 55.0

    with (created[0] / "log.csv").open("r", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    speeds = [float(r[3]) for r in rows[1:]]
    assert max(speeds) <= 55.0
