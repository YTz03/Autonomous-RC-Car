"""Count laps on a real track, from the camera picture alone.

Two checks run on every frame and agree or disagree on each crossing of the start:

* the start line, a blue band across the road (white board), which gives the exact frame;
* the start view, the room seen from the start, which works on tracks with no line.

A lap counts once. Candidates closer than ``MERGE_FRAMES`` are the same crossing, and a
new lap needs about the distance of the previous one (the distance is the integral of the
commanded speed, so it is a trigger only and never the lap length).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

# Start view: upper part of the picture (the room), matched block by block against the first frames.
VIEW_W, VIEW_H, VIEW_ROWS = 160, 90, 40
VIEW_BLOCK, VIEW_PAD = 20, 6
VIEW_MIN = 0.6  # a start-view match must reach this
VIEW_DROP = 0.05  # a peak counts once the match has fallen this far from its highest value
VIEW_REF_FRAMES = 3
VIEW_LEFT = 0.5  # the car has left the start view once the match falls below this, after it was seen
ARM_AWAY_FRAMES = 90  # ...and has stayed away this long (3 s): no lap can be driven in less time

# Start line: blue band in the bottom 40% of the picture.
LINE_W, LINE_H, LINE_TOP = 320, 180, 90
LINE_MIN_COVER = 0.10  # fraction of the row's width
LINE_PEAK = 0.20  # a sighting must reach this on some row
LINE_MIN_LEN = 3
LINE_MIN_ROAD = 0.10
LINE_MIN_DY = 9
LINE_GAP = 3

# Chequered finish strip (colour mat): a band of rows where the road is split into several white squares.
# Dashes have one or two white runs per row, arrows and the yellow bars have no white runs, so they do not match.
CHEQ_MIN_RUNS = 4  # white squares per row
CHEQ_MIN_ROWS = 3  # rows in a row (one above another) whose square edges line up
CHEQ_EDGE_TOL = 3  # pixels
CHEQ_WHITE_MIN, CHEQ_WHITE_MAX = 0.25, 0.75  # share of the row that is white

# Laps. The first lap is armed by the car leaving the start view (not by distance, which depends on
# the track and the speed setting). Later laps are expected at 75-125% of the previous lap's distance.
LAP_LO, LAP_HI = 0.75, 1.25
MERGE_FRAMES = 60


def _same_edges(a: np.ndarray, b: np.ndarray) -> bool:
    """True when two rows have their square edges at the same x (within a few pixels)."""
    if len(a) != len(b) or len(a) == 0:
        return False
    return bool(np.all(np.abs(a - b) <= CHEQ_EDGE_TOL))


@dataclass
class LapTelemetry:
    laps: int = 0
    lap_frames: list[int] = field(default_factory=list)
    lap_sources: list[str] = field(default_factory=list)  # "line" or "view"

    def to_dict(self) -> dict:
        return {"laps_completed": self.laps, "lap_frames": list(self.lap_frames), "lap_sources": list(self.lap_sources)}


class LapCounter:
    def __init__(self) -> None:
        self._frame = -1
        self._dist = 0.0
        self._last_t: float | None = None
        self._view_ref: np.ndarray | None = None
        self._view_ref_parts: list[np.ndarray] = []
        self._view_peak: tuple[float, int, float] | None = None  # (score, frame, distance) of the current peak
        self._view_scores_tail: list[float] = []
        self._line_group: list[tuple[int, float, float, float]] = []  # (frame, cover, y, road) while a band is on screen
        self._pending: list[tuple[int, float, str]] = []  # (frame, distance, source) of candidates not yet counted
        self.telemetry = LapTelemetry()
        self._prev_dist: float | None = None
        self._last_lap_len: float | None = None
        self._start_seen = False
        self._armed = False  # True once the car has left the start view
        self._arm_frame = -1
        self._away_run = 0
        self._cheq_frames: list[int] = []

    @property
    def laps(self) -> int:
        return self.telemetry.laps

    def update(self, image_bgr: np.ndarray, speed_pct: float, timestamp_s: float) -> int:
        """Feed one picture and the commanded speed; returns the laps counted so far."""
        self._frame += 1
        f = self._frame
        if self._last_t is None:
            dt = 0.0
        else:
            dt = max(0.0, min(0.5, timestamp_s - self._last_t))
        self._last_t = timestamp_s
        self._dist += max(0.0, float(speed_pct)) * dt

        small = cv2.resize(image_bgr, (LINE_W, LINE_H), interpolation=cv2.INTER_AREA)
        view_score = self._view_match(small)
        self._line_check(small, f)
        self._chequer_check(small, f)
        self._view_check(view_score, f)
        self._count_pending(f)
        return self.laps

    # ---- start view -------------------------------------------------
    def _view_match(self, small: np.ndarray) -> float | None:
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        g = cv2.resize(gray, (VIEW_W, VIEW_H), interpolation=cv2.INTER_AREA)[:VIEW_ROWS].astype(np.float32)
        if self._view_ref is None:
            self._view_ref_parts.append(g)
            if len(self._view_ref_parts) >= VIEW_REF_FRAMES:
                self._view_ref = np.mean(self._view_ref_parts, axis=0)
                self._view_ref_parts = []
            return 1.0  # the reference frames are the start view by definition
        scores = []
        ref = self._view_ref
        for y in range(0, VIEW_ROWS - VIEW_BLOCK + 1, VIEW_BLOCK):
            for x in range(0, VIEW_W - VIEW_BLOCK + 1, VIEW_BLOCK):
                tpl = ref[y : y + VIEW_BLOCK, x : x + VIEW_BLOCK]
                x0 = max(0, x - VIEW_PAD)
                strip = g[y : y + VIEW_BLOCK, x0 : min(VIEW_W, x + VIEW_BLOCK + VIEW_PAD)]
                if strip.shape[1] < VIEW_BLOCK:
                    continue
                scores.append(float(cv2.matchTemplate(strip, tpl, cv2.TM_CCOEFF_NORMED).max()))
        if not scores:
            return None
        scores.sort(reverse=True)
        k = max(1, int(0.6 * len(scores)))
        return float(np.mean(scores[:k]))

    def _view_check(self, score: float | None, f: int) -> None:
        if score is None:
            return
        if score >= VIEW_MIN:
            self._start_seen = True
        if not self._armed:
            # the car is still at the start: only leaving the start view arms the counter
            if self._start_seen and score < VIEW_LEFT:
                self._away_run += 1
                if self._away_run >= ARM_AWAY_FRAMES:
                    self._armed = True
                    self._arm_frame = f
            else:
                self._away_run = 0
            return
        if score >= VIEW_MIN and (self._view_peak is None or score > self._view_peak[0]):
            self._view_peak = (score, f, self._dist)
        if self._view_peak is not None and score <= self._view_peak[0] - VIEW_DROP:
            _, pf, pd = self._view_peak
            self._pending.append((pf, pd, "view"))
            self._view_peak = None

    # ---- start line -------------------------------------------------
    def _line_check(self, small: np.ndarray, f: int) -> None:
        roi = small[LINE_TOP:, :]
        hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
        blue = cv2.inRange(hsv, (100, 110, 50), (125, 255, 255))
        blue = cv2.morphologyEx(blue, cv2.MORPH_CLOSE, np.ones((1, 21), np.uint8))
        cover = (blue > 0).sum(axis=1) / float(LINE_W)
        row = int(np.argmax(cover))
        c = float(cover[row])
        if c >= LINE_MIN_COVER:
            white = cv2.inRange(hsv, (0, 0, 170), (179, 60, 255))
            road = float((white > 0).mean())
            self._line_group.append((f, c, float(row + LINE_TOP), road))
            return
        self._close_line_group()

    def _chequer_check(self, small: np.ndarray, f: int) -> None:
        roi = small[LINE_TOP:, :]
        hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
        white = cv2.inRange(hsv, (0, 0, 200), (179, 60, 255))
        white = cv2.morphologyEx(white, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
        # a chequer row: several white squares, and the square edges fall at the same x in row after row
        prev, streak, best = None, 0, 0
        for r in white:
            share = float((r > 0).mean())
            edges = np.flatnonzero(np.diff(np.concatenate([[0], (r > 0).astype(np.int8), [0]])))
            qualifies = (
                CHEQ_WHITE_MIN <= share <= CHEQ_WHITE_MAX and (len(edges) // 2) >= CHEQ_MIN_RUNS
            )
            if qualifies and prev is not None and _same_edges(prev, edges):
                streak += 1
            elif qualifies:
                streak = 1
            else:
                streak = 0
            best = max(best, streak)
            prev = edges if qualifies else None
        if best >= CHEQ_MIN_ROWS:
            self._cheq_frames.append(f)
        # a chequered band is counted when it has passed, like a line
        if self._cheq_frames and f - self._cheq_frames[-1] > LINE_GAP:
            self._pending.append((self._cheq_frames[0], self._dist, "chequer"))
            self._cheq_frames = []

    def _close_line_group(self) -> None:
        g = self._line_group
        self._line_group = []
        if len(g) < LINE_MIN_LEN:
            return
        peak = max(x[1] for x in g)
        road = float(np.mean([x[3] for x in g]))
        dy = g[-1][2] - g[0][2]
        if peak < LINE_PEAK or road < LINE_MIN_ROAD:
            return
        if self.telemetry.laps > 0 and dy < LINE_MIN_DY:
            return
        first_frame = g[0][0]
        self._pending.append((first_frame, self._dist, "line"))

    # ---- counting ---------------------------------------------------
    def _count_pending(self, f: int) -> None:
        # A line band is exact, so a view candidate waits MERGE_FRAMES for a line that may still
        # close near it; the line then wins and the crossing is counted once.
        if self._line_group and f - self._line_group[-1][0] <= LINE_GAP:
            return
        if self._line_group:
            self._close_line_group()
        lines = sorted(p for p in self._pending if p[2] in ("line", "chequer"))
        views = sorted(p for p in self._pending if p[2] == "view")
        ready, keep = [], []
        for frame, dist, source in views:
            if f - frame < MERGE_FRAMES:
                keep.append((frame, dist, source))
            elif any(abs(frame - lf) < MERGE_FRAMES for lf, _, _ in lines):
                continue  # a line crossing is the same lap and is more exact
            else:
                ready.append((frame, dist, source))
        ready += lines
        self._pending = keep
        for frame, dist, source in sorted(ready):
            self._try_count(frame, dist, source)

    def _try_count(self, frame: int, dist: float, source: str) -> None:
        if not self._armed or frame <= self._arm_frame:
            return  # still at the start: a start line or start view here is not a lap
        if self.telemetry.laps > 0:
            L = self._last_lap_len or dist
            prev = self._prev_dist or 0.0
            if not (prev + LAP_LO * L <= dist <= prev + LAP_HI * L):
                return
        if self.telemetry.lap_frames and frame - self.telemetry.lap_frames[-1] < MERGE_FRAMES:
            return  # same crossing reported twice
        self.telemetry.laps += 1
        self.telemetry.lap_frames.append(frame)
        self.telemetry.lap_sources.append(source)
        self._last_lap_len = dist - (self._prev_dist or 0.0)
        self._prev_dist = dist

    def close(self) -> None:
        """Finish any open band or peak at the end of a run."""
        self._close_line_group()
        if self._view_peak is not None:
            _, pf, pd = self._view_peak
            self._pending.append((pf, pd, "view"))
            self._view_peak = None
        self._count_pending(self._frame + 10**9)
