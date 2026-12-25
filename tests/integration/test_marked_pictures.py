"""The middle of the road against dashes and edge lines marked by hand in real recordings.

``tests/data/road_marks`` holds floor-only pictures and clips of the white and pink boards (and,
for information, of a dark printed mat).  ``marks.json`` gives, in pixels, the dashes from near to
far and some points of the edge line on each side.
"""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from autonomous_rc_car.core_pipeline.contracts import Frame, LanePerceptionResult
from autonomous_rc_car.lane_perception import RoadDetector
from autonomous_rc_car.lane_perception.floor_plane import FOCAL, CENTRE_U, H, K1, W

DATA = Path(__file__).parents[1] / "data" / "road_marks"
MARKS = json.loads((DATA / "marks.json").read_text(encoding="utf-8"))
SCALE = MARKS["size"][0] / W
STOP = 0.30  # below this confidence the controller stops the car
FAR = 4.5  # camera heights; dashes further away are not checked


def _floor(px) -> np.ndarray:
    """Pixels to the floor in camera heights, with the camera tilt the boards were recorded with."""
    px = np.asarray(px, float).reshape(-1, 2)
    ud, vd = px[:, 0] / SCALE - CENTRE_U, px[:, 1] / SCALE - H / 2
    u, v = ud, vd
    for _ in range(6):
        g = 1.0 + K1 * (u * u + v * v) / (W / 2) ** 2
        u, v = ud / g, vd / g
    z = FOCAL / np.maximum(v + H / 2 - 0.51 * H, 1e-3)
    return np.column_stack([u * z / FOCAL, z])


def _dense(line: np.ndarray) -> np.ndarray:
    if len(line) < 2:
        return line
    along = np.r_[0.0, np.cumsum(np.hypot(*np.diff(line, axis=0).T))]
    at = np.arange(0.0, along[-1] + 1e-9, 0.05)
    return np.column_stack([np.interp(at, along, line[:, i]) for i in (0, 1)])


def _reported(seen: LanePerceptionResult) -> np.ndarray:
    line = _floor(seen.center_line_px)
    return _dense(line[line[:, 1] < 8.0])  # pixels just below the horizon are too far away to measure


def _faults(seen: LanePerceptionResult, marks: dict) -> list[str]:
    """What is wrong with the reported middle in a marked picture."""
    if not seen.valid or seen.confidence < STOP or seen.center_line_px is None or len(seen.center_line_px) < 2:
        return ["no road"]
    line = _reported(seen)
    if len(line) < 2:
        return ["no road"]
    dashes = _floor(marks["dashes"])
    edges = {side: _floor(marks[side]) for side in ("left", "right")}
    way = _dense(dashes)
    beside = [np.hypot(*(way[:, None] - e[None]).transpose(2, 0, 1)).min() for e in edges.values() if len(e)]
    allowed = 0.25 * min(beside, default=1.4)
    near = dashes[dashes[:, 1] < FAR]
    away = np.hypot(*(near[:, None] - line[None]).transpose(2, 0, 1)).min(axis=1)
    faults = ["beside the dashes"] if (away > allowed).any() else []
    along = np.gradient(line, axis=0)
    for side, points in edges.items():
        for p in points[points[:, 1] < FAR]:
            i = int(np.hypot(*(line - p).T).argmin())
            if 0 < i < len(line) - 1:
                (dx, dz), (ax, az) = p - line[i], along[i]
                right = dx * az - dz * ax > 0
                if right != (side == "right"):
                    faults.append(f"past the {side} edge")
                    break
    return faults


def _show(detector: RoadDetector, image: np.ndarray, times: int = 8) -> LanePerceptionResult:
    """A new road is only trusted after several pictures, so show the same one several times."""
    for i in range(times):
        seen = detector.process(Frame(image=image, frame_index=i, timestamp_s=0.04 * i))
    return seen


def score(board: str) -> tuple[float, list[str]]:
    """Share of the marked pictures with three or more dashes that are right, and what is wrong in the others."""
    pictures = [m for m in MARKS["pictures"] if m["board"] == board and len(m["dashes"]) >= 3]
    wrong = []
    for marks in pictures:
        faults = _faults(_show(RoadDetector(), cv2.imread(str(DATA / marks["name"]))), marks)
        if faults:
            wrong.append(f"{marks['name']}: {', '.join(faults)}")
    return 1.0 - len(wrong) / len(pictures), wrong


@pytest.mark.parametrize("boards", [("home", "white"), ("pink",)], ids=["white", "pink"])
def test_the_middle_is_on_the_dashes(boards: tuple[str, ...]) -> None:
    results = [score(b) for b in boards]
    counts = [sum(m["board"] == b and len(m["dashes"]) >= 3 for m in MARKS["pictures"]) for b in boards]
    share = sum(s * n for (s, _), n in zip(results, counts)) / sum(counts)
    wrong = [w for _, names in results for w in names]
    print(f"{'+'.join(boards)}: {100 * share:.0f}% of {sum(counts)}", *wrong, sep="\n  ")
    assert share >= 0.95, wrong
    assert not [w for w in wrong if "edge" in w]


@pytest.mark.parametrize("clip", MARKS["clips"], ids=lambda c: c["name"][:-4])
def test_a_drive_never_changes_to_the_other_side_of_a_line(clip: dict) -> None:
    marked = {m["frame"] - clip["first"]: m for m in MARKS["pictures"] if m["run"] == clip["run"]}
    detector, video = RoadDetector(), cv2.VideoCapture(str(DATA / clip["name"]))
    wrong, last, off_board = [], None, clip.get("off_board_from", 10**6)
    i = 0
    while (read := video.read())[0]:
        seen = detector.process(Frame(image=read[1], frame_index=i, timestamp_s=0.04 * i))
        trusted = seen.valid and seen.confidence >= STOP and seen.center_line_px is not None
        if i in marked and i >= 10:
            wrong += [f"picture {i}: {fault}" for fault in _faults(seen, marked[i])]
        line = None
        if trusted and i < off_board:
            line = _reported(seen)
            line = line[(line[:, 1] > 2.0) & (line[:, 1] < 3.5) & (np.abs(line[:, 0]) < 2.0)]
            if last is not None and len(last) and len(line):
                step = np.median(np.hypot(*(line[:, None] - last[None]).transpose(2, 0, 1)).min(axis=1))
                if step > 0.45:
                    wrong.append(f"picture {i}: jumps {step:.2f}")
        last = line
        if trusted and i >= off_board + 25:
            wrong.append(f"picture {i}: still trusted off the board")
        i += 1
    print(clip["name"], *wrong[:20], sep="\n  ")
    assert i > 100
    assert not wrong
