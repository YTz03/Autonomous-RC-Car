"""Replay recorded car runs through LaneDetector and render diagnostic contact sheets."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import cv2
import numpy as np

from autonomous_rc_car.core_pipeline.config import ControlConfig, PerceptionConfig
from autonomous_rc_car.core_pipeline.contracts import Frame
from autonomous_rc_car.driving_controller.controller import DrivingController
from autonomous_rc_car.lane_perception.detector import LaneDetector


def replay_run(run_dir: Path, out_dir: Path) -> dict[str, object]:
    meta = json.loads((run_dir / "meta.json").read_text(encoding="utf-8"))
    pcfg = PerceptionConfig(**meta["config"]["perception"])
    ccfg = ControlConfig(**meta["config"]["control"])

    det = LaneDetector(pcfg)
    ctrl = DrivingController(ccfg)

    cap = cv2.VideoCapture(str(run_dir / "raw.mp4"))
    if not cap.isOpened():
        raise RuntimeError(f"Could not open video: {run_dir / 'raw.mp4'}")

    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
    if total_frames >= 24:
        sample_indices = {int(round(i * (total_frames - 1) / 23.0)) for i in range(24)}
    else:
        sample_indices = set(range(max(1, total_frames)))

    kinds: dict[str, int] = {}
    lr_counts = {"L+R": 0, "L_only": 0, "R_only": 0, "neither": 0, "lost": 0}
    jumps: list[float] = []
    proc_ms: list[float] = []
    glare_single_ge_030 = 0
    prev_xn: float | None = None
    cells: list[np.ndarray] = []

    idx = 0
    while True:
        ok, img = cap.read()
        if not ok:
            break
        frame = Frame(image=img, frame_index=idx, timestamp_s=idx / fps)
        t0 = time.perf_counter()
        res = det.process(frame)
        dt_ms = (time.perf_counter() - t0) * 1000.0
        proc_ms.append(dt_ms)
        cmd = ctrl.update(res, frame.timestamp_s)

        di = res.debug_info or {}
        mk = str(di.get("match_kind", "none"))
        kinds[mk] = kinds.get(mk, 0) + 1

        l_px = di.get("left_line_px")
        r_px = di.get("right_line_px")

        if not res.valid:
            lr_counts["lost"] += 1
            prev_xn = None
        else:
            if l_px is not None and r_px is not None:
                lr_counts["L+R"] += 1
            elif l_px is not None:
                lr_counts["L_only"] += 1
            elif r_px is not None:
                lr_counts["R_only"] += 1
            else:
                lr_counts["neither"] += 1

            xn = float(np.polyval(det._smooth_px, 0.15)) if det._smooth_px is not None else None
            if xn is not None and prev_xn is not None:
                jumps.append(abs(xn - prev_xn))
            prev_xn = xn

        if idx >= 45 and mk == "single" and res.confidence >= 0.30:
            glare_single_ge_030 += 1

        if idx in sample_indices:
            vis = img.copy()
            thick = max(3, int(round(vis.shape[1] / 200.0)))
            if res.valid:
                if l_px is not None and len(l_px) >= 2:
                    cv2.polylines(
                        vis,
                        [np.asarray(l_px, dtype=np.int32)],
                        False,
                        (0, 220, 0),
                        max(2, thick - 1),
                        cv2.LINE_AA,
                    )
                if r_px is not None and len(r_px) >= 2:
                    cv2.polylines(
                        vis,
                        [np.asarray(r_px, dtype=np.int32)],
                        False,
                        (0, 140, 255),
                        max(2, thick - 1),
                        cv2.LINE_AA,
                    )
                if res.center_line_px is not None and len(res.center_line_px) >= 2:
                    cv2.polylines(
                        vis,
                        [np.asarray(res.center_line_px, dtype=np.int32)],
                        False,
                        (0, 255, 255),
                        thick,
                        cv2.LINE_AA,
                    )
            thumb = cv2.resize(vis, (360, 202))
            lbl = (
                f"f{idx} {mk[:8]} L:{int(l_px is not None)} R:{int(r_px is not None)} "
                f"c:{res.confidence:.2f} spd:{cmd.speed:.0f}%"
            )
            cv2.rectangle(thumb, (0, 182), (360, 202), (0, 0, 0), -1)
            col = (0, 255, 255) if cmd.speed > 0 else (100, 100, 255)
            cv2.putText(thumb, lbl, (4, 197), cv2.FONT_HERSHEY_SIMPLEX, 0.37, col, 1, cv2.LINE_AA)
            cells.append(thumb)

        idx += 1

    cap.release()

    out_dir.mkdir(parents=True, exist_ok=True)
    while len(cells) < 24:
        cells.append(np.zeros((202, 360, 3), dtype=np.uint8))
    rows = [np.hstack(cells[r * 4 : (r + 1) * 4]) for r in range(6)]
    sheet = np.vstack(rows)
    sheet_path = out_dir / f"{run_dir.name}_sheet.jpg"
    cv2.imwrite(str(sheet_path), sheet, [cv2.IMWRITE_JPEG_QUALITY, 88])

    mean_jump = float(np.mean(jumps)) if jumps else 0.0
    p95_jump = float(np.percentile(jumps, 95)) if jumps else 0.0
    max_jump = float(np.max(jumps)) if jumps else 0.0
    mean_ms = float(np.mean(proc_ms)) if proc_ms else 0.0

    summary = {
        "run": run_dir.name,
        "frames": idx,
        "kinds": kinds,
        "outer_lines": lr_counts,
        "jump_mean": mean_jump,
        "jump_p95": p95_jump,
        "jump_max": max_jump,
        "mean_ms": mean_ms,
        "single_ge45_conf030": glare_single_ge_030,
        "sheet": str(sheet_path),
    }
    print(
        f"{run_dir.name}: frames={idx} triplet={kinds.get('triplet', 0)} "
        f"dashed_solid={kinds.get('dashed_solid', 0)} solid_pair={kinds.get('solid_pair', 0)} "
        f"single={kinds.get('single', 0)} holding={kinds.get('holding', 0)} "
        f"lost={lr_counts['lost']} L+R={lr_counts['L+R']} "
        f"jump(mean/p95/max)={mean_jump:.2f}/{p95_jump:.2f}/{max_jump:.2f} "
        f"ms={mean_ms:.2f} f>=45_single>=0.3={glare_single_ge_030} -> {sheet_path}"
    )
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Replay recorded car runs through LaneDetector.")
    parser.add_argument("run_dirs", nargs="+", help="Run directories containing raw.mp4 and meta.json")
    parser.add_argument("--out", default="/workspace/runs/_replay", help="Output directory for contact sheets")
    args = parser.parse_args()

    out_dir = Path(args.out)
    for r in args.run_dirs:
        replay_run(Path(r), out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
