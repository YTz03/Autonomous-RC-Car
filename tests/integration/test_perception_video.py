"""Integration tests for 002-lane-perception on real FPV videos 4.mp4 and 8.mp4."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from autonomous_rc_car.cli import main
from autonomous_rc_car.core_pipeline.config import PerceptionConfig
from autonomous_rc_car.core_pipeline.contracts import NullCommandSink
from autonomous_rc_car.core_pipeline.pipeline import Pipeline
from autonomous_rc_car.core_pipeline.recorder import RunRecorder, make_unique_run_dir
from autonomous_rc_car.core_pipeline.sources import VideoFileSource
from autonomous_rc_car.lane_perception.detector import LaneDetector
from autonomous_rc_car.lane_perception.overlay import LaneOverlayRenderer


@pytest.mark.parametrize(
    ("video_path", "expected_frames", "drive_end_frame"),
    [
        ("data/videos/4.mp4", 818, 675),
        ("data/videos/8.mp4", 1455, 1455),
    ],
)
def test_real_fpv_videos_detection_rate_speed_and_parity(
    tmp_path: Path, video_path: str, expected_frames: int, drive_end_frame: int
) -> None:
    source = VideoFileSource(video_path, realtime=False)
    detector = LaneDetector(PerceptionConfig())
    overlay = LaneOverlayRenderer(debug_overlay=False)
    sink = NullCommandSink()
    run_dir = make_unique_run_dir(tmp_path, source.name)
    recorder = RunRecorder(run_dir=run_dir, fps=source.fps, size=source.size, config_snapshot={})

    valid_count = 0
    cxs: list[float] = []
    polarities_seen: set[str] = set()
    max_abs_curv = 0.0

    class CountingDetector:
        def process(self, frame):
            nonlocal valid_count, max_abs_curv
            res = detector.process(frame)
            if frame.frame_index < drive_end_frame:
                if res.debug_info and "polarity_used" in res.debug_info:
                    polarities_seen.add(str(res.debug_info["polarity_used"]))
                if res.valid and res.confidence >= 0.4:
                    valid_count += 1
                    max_abs_curv = max(max_abs_curv, abs(res.curvature))
                if res.valid and res.center_line_px is not None and len(res.center_line_px) >= 2:
                    cxs.append(float(res.center_line_px[len(res.center_line_px) // 2, 0]))
                else:
                    cxs.append(float("nan"))
            return res

    summary = Pipeline(
        source=source,
        sink=sink,
        perception=CountingDetector(),
        overlay=overlay,
        recorder=recorder,
    ).run()

    assert summary.frames == expected_frames
    assert summary.mean_fps >= 30.0
    detection_rate = valid_count / drive_end_frame
    assert detection_rate >= 0.90, f"{video_path} detection_rate={detection_rate:.3f}"

    cx_arr = np.asarray(cxs, dtype=np.float64)
    d1 = np.abs(np.diff(cx_arr))
    d1 = d1[~np.isnan(d1)]
    d2 = np.abs(cx_arr[2:] - 2.0 * cx_arr[1:-1] + cx_arr[:-2])
    d2 = d2[~np.isnan(d2)]
    median_d1 = float(np.median(d1)) if len(d1) else 999.0
    mean_d2 = float(np.mean(d2)) if len(d2) else 999.0
    assert median_d1 <= 8.0, f"{video_path} median_d1={median_d1:.2f}px"
    assert mean_d2 <= 10.0, f"{video_path} mean_d2={mean_d2:.2f}px"
    assert len(polarities_seen) == 1, f"{video_path} polarities={polarities_seen}"
    assert max_abs_curv >= 0.5, f"{video_path} max_abs_curv={max_abs_curv:.2f}"

    with (run_dir / "log.csv").open("r", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    assert len(rows) == expected_frames + 1

    cap = cv2.VideoCapture(str(run_dir / "overlay.mp4"))
    assert int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) == expected_frames
    cap.set(cv2.CAP_PROP_POS_FRAMES, expected_frames // 2)
    ok, frame = cap.read()
    cap.release()
    assert ok
    # Yellow pixels exist on rendered overlay frame
    yellowish = (frame[:, :, 0] < 80) & (frame[:, :, 1] > 180) & (frame[:, :, 2] > 180)
    assert yellowish.sum() > 20


def test_cli_debug_overlay_flag_records_meta(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    rc = main(
        [
            "--video",
            "data/videos/4.mp4",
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
