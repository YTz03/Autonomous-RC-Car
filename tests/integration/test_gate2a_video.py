"""End-to-end Gate 2a integration tests on the real FPV video 4.mp4."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from autonomous_rc_car.cli import main
from autonomous_rc_car.core_pipeline.config import CarConfig, ControlConfig, PerceptionConfig
from autonomous_rc_car.core_pipeline.contracts import NullCommandSink
from autonomous_rc_car.core_pipeline.pipeline import Pipeline
from autonomous_rc_car.core_pipeline.recorder import RunRecorder, make_unique_run_dir
from autonomous_rc_car.core_pipeline.sources import VideoFileSource
from autonomous_rc_car.driving_controller import DrivingController, real_car
from autonomous_rc_car.lane_perception.road_detector import RoadDetector
from autonomous_rc_car.lane_perception.overlay import LaneOverlayRenderer


@pytest.mark.parametrize(
    ("video_path", "expected_frames", "drive_end_frame"),
    [
        ("tests/data/videos/4.mp4", 818, 675),
    ],
)
def test_gate2a_real_videos_controls_smoothness_and_parity(
    tmp_path: Path, video_path: str, expected_frames: int, drive_end_frame: int
) -> None:
    source = VideoFileSource(video_path, realtime=False)
    detector = RoadDetector(PerceptionConfig())
    controller = DrivingController(ControlConfig(), real_car(CarConfig()))
    overlay = LaneOverlayRenderer(debug_overlay=False, show_controls=True)
    sink = NullCommandSink()
    run_dir = make_unique_run_dir(tmp_path, source.name)
    recorder = RunRecorder(run_dir=run_dir, fps=source.fps, size=source.size, config_snapshot={})

    valid_count = 0
    cxs: list[float] = []

    class CountingDetector:
        def process(self, frame):
            nonlocal valid_count
            res = detector.process(frame)
            if frame.frame_index < drive_end_frame:
                if res.valid and res.confidence >= 0.4:
                    valid_count += 1
                # where the line crosses a fixed image row; its length changes, so no fixed point will do
                cx = float("nan")
                if res.valid and res.center_line_px is not None and len(res.center_line_px) >= 2:
                    pts = np.asarray(res.center_line_px, dtype=np.float64)
                    pts = pts[np.argsort(pts[:, 1])]
                    row = 0.85 * frame.image.shape[0]
                    cx = float(np.interp(row, pts[:, 1], pts[:, 0], left=np.nan, right=np.nan))
                cxs.append(cx)
            return res

    summary = Pipeline(
        source=source,
        sink=sink,
        perception=CountingDetector(),
        control=controller,
        overlay=overlay,
        recorder=recorder,
    ).run()

    assert summary.frames == expected_frames
    assert summary.mean_fps >= 30.0
    detection_rate = valid_count / drive_end_frame
    assert detection_rate >= 0.90, f"{video_path} detection_rate={detection_rate:.3f}"

    cx_arr = np.asarray(cxs, dtype=np.float64)
    crossed = float(np.mean(~np.isnan(cx_arr)))
    assert crossed >= 0.90, f"{video_path} row crossed in {crossed:.3f} of frames"
    d1 = np.abs(np.diff(cx_arr))
    d1 = d1[~np.isnan(d1)]
    d2 = np.abs(cx_arr[2:] - 2.0 * cx_arr[1:-1] + cx_arr[:-2])
    d2 = d2[~np.isnan(d2)]
    median_d1 = float(np.median(d1)) if len(d1) else 999.0
    mean_d2 = float(np.mean(d2)) if len(d2) else 999.0
    assert median_d1 <= 8.0, f"{video_path} median_d1={median_d1:.2f}px"
    assert mean_d2 <= 10.0, f"{video_path} mean_d2={mean_d2:.2f}px"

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
            "tests/data/videos/4.mp4",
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


def test_cli_debug_overlay_flag_records_meta(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    rc = main(
        [
            "--video",
            "tests/data/videos/4.mp4",
            "--max-duration",
            "0.5",
            "--debug-overlay",
            "--runs-dir",
            str(runs_dir),
        ]
    )
    assert rc == 0
    created = [p for p in runs_dir.iterdir() if p.is_dir()]
    assert len(created) == 1
    meta = json.loads((created[0] / "meta.json").read_text(encoding="utf-8"))
    assert meta["config"]["perception"]["debug_overlay"] is True
