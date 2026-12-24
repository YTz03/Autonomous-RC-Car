"""Per-run artifact recorder (raw.mp4, overlay.mp4, log.csv, meta.json)."""

from __future__ import annotations

import csv
import json
import queue
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import cv2
import numpy as np

from autonomous_rc_car.core_pipeline.contracts import DrivingCommand, Frame, RunSummary, clamp_command


def make_unique_run_dir(
    runs_dir: str | Path,
    source_name: str,
    now: datetime | None = None,
    *,
    include_timestamp: bool = True,
) -> Path:
    """Create a collision-free run directory under runs_dir."""
    base = Path(runs_dir)
    base.mkdir(parents=True, exist_ok=True)
    safe_source = "".join(c if c.isalnum() or c in "-_" else "_" for c in source_name).strip("_") or "run"
    if include_timestamp:
        stamp = (now or datetime.now()).strftime("%Y%m%d_%H%M%S")
        stem = f"{stamp}_{safe_source}"
    else:
        stem = safe_source

    candidate = base / stem
    counter = 1
    while True:
        try:
            candidate.mkdir(parents=False, exist_ok=False)
            return candidate
        except FileExistsError:
            candidate = base / f"{stem}_{counter:02d}"
            counter += 1


class RunRecorder:
    """Records original video, overlay video, 1:1 command CSV, and metadata JSON."""

    def __init__(
        self,
        run_dir: str | Path,
        fps: float,
        size: tuple[int, int],
        config_snapshot: dict[str, Any],
        extra_meta_provider: Callable[[], dict[str, Any]] | None = None,
        topdown_provider: Callable[[], np.ndarray] | None = None,
        topdown_size: tuple[int, int] = (640, 480),
    ) -> None:
        self.run_dir = Path(run_dir)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.fps = float(fps)
        self.size = (int(size[0]), int(size[1]))
        self._config_snapshot = config_snapshot
        self._extra_meta_provider = extra_meta_provider
        self._topdown_provider = topdown_provider
        self._topdown_size = (int(topdown_size[0]), int(topdown_size[1]))
        self._created_at = datetime.now(timezone.utc).isoformat()
        self._closed = False
        self._last: tuple[Frame, DrivingCommand] | None = None  # last one written

        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        self._raw_path = self.run_dir / "raw.mp4"
        self._overlay_path = self.run_dir / "overlay.mp4"
        self._csv_path = self.run_dir / "log.csv"
        self._meta_path = self.run_dir / "meta.json"

        self._raw_writer = cv2.VideoWriter(str(self._raw_path), fourcc, self.fps, self.size)
        self._overlay_writer = cv2.VideoWriter(str(self._overlay_path), fourcc, self.fps, self.size)
        if not self._raw_writer.isOpened() or not self._overlay_writer.isOpened():
            self._raw_writer.release()
            self._overlay_writer.release()
            raise RuntimeError(f"Failed to initialize VideoWriter in {self.run_dir}")

        self._topdown_writer: cv2.VideoWriter | None = None
        if self._topdown_provider is not None:
            self._topdown_path = self.run_dir / "topdown.mp4"
            self._topdown_writer = cv2.VideoWriter(
                str(self._topdown_path), fourcc, self.fps, self._topdown_size
            )
            if not self._topdown_writer.isOpened():
                self._raw_writer.release()
                self._overlay_writer.release()
                self._topdown_writer.release()
                raise RuntimeError(f"Failed to initialize topdown VideoWriter in {self.run_dir}")

        self._csv_file = self._csv_path.open("w", newline="", encoding="utf-8")
        self._csv_writer = csv.writer(self._csv_file)
        self._csv_writer.writerow(["time", "frame", "wheel", "speed"])

        # Video encoding runs beside the driving loop so it cannot slow steering down.
        self._queue: queue.Queue[tuple | None] = queue.Queue(maxsize=60)
        self._write_error: BaseException | None = None
        self._worker = threading.Thread(target=self._write_loop, name="rc-recorder", daemon=True)
        self._worker.start()

    def _write_loop(self) -> None:
        while True:
            item = self._queue.get()
            if item is None:
                return
            if self._write_error is not None:
                continue  # keep draining so the driving loop never blocks
            try:
                self._encode(*item)
            except BaseException as exc:  # surfaced on the next call
                self._write_error = exc

    def _encode(
        self, raw_img: np.ndarray, ovl_img: np.ndarray, td_img: np.ndarray | None, row: list
    ) -> None:
        if raw_img.shape[1] != self.size[0] or raw_img.shape[0] != self.size[1]:
            raw_img = cv2.resize(raw_img, self.size)
        if ovl_img.shape[1] != self.size[0] or ovl_img.shape[0] != self.size[1]:
            ovl_img = cv2.resize(ovl_img, self.size)
        self._raw_writer.write(raw_img)
        self._overlay_writer.write(ovl_img)
        if self._topdown_writer is not None and td_img is not None:
            if td_img.shape[1] != self._topdown_size[0] or td_img.shape[0] != self._topdown_size[1]:
                td_img = cv2.resize(td_img, self._topdown_size)
            self._topdown_writer.write(td_img)
        self._csv_writer.writerow(row)

    def write_frame(
        self,
        frame: Frame,
        overlay_image: np.ndarray,
        cmd: DrivingCommand,
    ) -> None:
        """Write one processed frame, its overlay image, and one CSV command row."""
        if self._closed:
            return
        safe_cmd = clamp_command(cmd)
        if self._last is not None:  # repeats for passed pictures keep the videos at real speed
            last, last_cmd = self._last
            for index in range(last.frame_index + 1, frame.frame_index):
                share = (index - last.frame_index) / (frame.frame_index - last.frame_index)
                passed_s = last.timestamp_s + share * (frame.timestamp_s - last.timestamp_s)
                self._enqueue(Frame(last.image, index, round(passed_s, 6)), last.image, last_cmd)
        self._enqueue(frame, overlay_image, safe_cmd)
        self._last = (frame, safe_cmd)

    def _enqueue(self, frame: Frame, overlay_image: np.ndarray, cmd: DrivingCommand) -> None:
        if self._write_error is not None:
            raise RuntimeError("Run recording failed") from self._write_error
        td_img = None
        if self._topdown_writer is not None and self._topdown_provider is not None:
            td_img = self._topdown_provider()  # reads simulator state, so not in the worker
        row = [
            f"{frame.timestamp_s:.3f}",
            int(frame.frame_index),
            f"{cmd.wheel:.1f}",
            f"{cmd.speed:.1f}",
        ]
        self._queue.put((frame.image, overlay_image, td_img, row))

    def close(
        self,
        summary: RunSummary,
        extra_meta: dict[str, Any] | None = None,
    ) -> None:
        """Flush and close video/CSV writers and write meta.json (idempotent)."""
        if self._closed:
            return
        self._closed = True
        self._queue.put(None)
        self._worker.join()
        try:
            self._raw_writer.release()
        finally:
            try:
                self._overlay_writer.release()
            finally:
                if self._topdown_writer is not None:
                    self._topdown_writer.release()
                try:
                    self._csv_file.flush()
                    self._csv_file.close()
                finally:
                    meta = {
                        "source": summary.source,
                        "frames": summary.frames,
                        "duration_s": round(summary.duration_s, 6),
                        "mean_fps": round(summary.mean_fps, 3),
                        "source_fps": round(summary.source_fps, 6),
                        "fps_fallback_used": summary.fps_fallback_used,
                        "stopped_reason": summary.stopped_reason,
                        "run_dir": str(self.run_dir),
                        "created_at": self._created_at,
                        "config": self._config_snapshot,
                    }
                    if self._extra_meta_provider is not None:
                        meta.update(self._extra_meta_provider())
                    if extra_meta:
                        meta.update(extra_meta)
                    self._meta_path.write_text(
                        json.dumps(meta, indent=2) + "\n",
                        encoding="utf-8",
                    )
