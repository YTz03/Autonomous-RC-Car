"""Unit tests for RunRecorder and collision-free run directory naming."""

from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

from autonomous_rc_car.core_pipeline.contracts import DrivingCommand, Frame, RunSummary
from autonomous_rc_car.core_pipeline.recorder import RunRecorder, make_unique_run_dir


def test_make_unique_run_dir_handles_same_second_collisions(tmp_path: Path) -> None:
    ts = datetime(2026, 12, 13, 12, 0, 0)
    d1 = make_unique_run_dir(tmp_path, "video", now=ts)
    d2 = make_unique_run_dir(tmp_path, "video", now=ts)
    d3 = make_unique_run_dir(tmp_path, "video", now=ts)

    assert d1.name == "20261213_120000_video"
    assert d2.name == "20261213_120000_video_01"
    assert d3.name == "20261213_120000_video_02"
    assert len({d1, d2, d3}) == 3


def test_recorder_writes_videos_csv_skipped_frames_and_meta(tmp_path: Path) -> None:
    run_dir = make_unique_run_dir(tmp_path, "video")
    size = (64, 48)
    fps = 25.0
    rec = RunRecorder(run_dir=run_dir, fps=fps, size=size, config_snapshot={"run": {"source": "video"}})

    for idx in range(3):
        raw = np.full((48, 64, 3), idx * 40, dtype=np.uint8)
        ovl = np.full((48, 64, 3), 255 - idx * 40, dtype=np.uint8)
        frame = Frame(image=raw, frame_index=idx, timestamp_s=idx / fps)
        rec.write_frame(frame, ovl, DrivingCommand(wheel=55.25, speed=60.0, state="RUN"))

    # pictures 3 and 4 never arrived
    late = Frame(image=np.zeros((48, 64, 3), dtype=np.uint8), frame_index=5, timestamp_s=0.26)
    rec.write_frame(late, late.image, DrivingCommand(wheel=20.0, speed=30.0, state="RUN"))

    summary = RunSummary(
        source="video",
        frames=4,
        duration_s=3 / fps,
        mean_fps=120.0,
        source_fps=fps,
        fps_fallback_used=False,
        stopped_reason="eof",
        run_dir=str(run_dir),
    )
    rec.close(summary)
    rec.close(summary)  # idempotent

    with (run_dir / "log.csv").open("r", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    assert rows[0] == ["time", "frame", "wheel", "speed"]
    assert len(rows) == 7
    assert rows[1] == ["0.000", "0", "55.2", "60.0"]
    assert rows[4] == ["0.140", "3", "55.2", "60.0"]
    assert rows[5] == ["0.200", "4", "55.2", "60.0"]
    assert rows[6] == ["0.260", "5", "20.0", "30.0"]

    meta = json.loads((run_dir / "meta.json").read_text(encoding="utf-8"))
    assert meta["frames"] == 4
    assert meta["stopped_reason"] == "eof"
    assert meta["config"] == {"run": {"source": "video"}}

    for name in ("raw.mp4", "overlay.mp4"):
        cap = cv2.VideoCapture(str(run_dir / name))
        assert cap.isOpened()
        assert int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) == 6
        assert int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) == 64
        assert int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) == 48
        cap.release()
