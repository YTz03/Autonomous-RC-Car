"""Lap counter on synthetic pictures: a start view (the room), a start line (blue band) and speed."""

import json

import numpy as np
import pytest

from autonomous_rc_car.lane_perception import LapCounter

FPS = 30.0
SPEED = 50.0  # percent; distance per frame = SPEED / FPS


def room(seed: int) -> np.ndarray:
    """Upper picture: a textured room, different for each seed. Road below is plain white."""
    img = np.full((180, 320, 3), 255, np.uint8)
    rng = np.random.default_rng(seed)
    img[:90] = rng.integers(0, 255, size=(90, 320, 3), dtype=np.uint8)
    return img


def with_line(img: np.ndarray) -> np.ndarray:
    out = img.copy()
    out[168:174, :] = (255, 0, 0)  # blue in BGR: a band across the whole road
    return out


def run(frames: list[tuple[np.ndarray, float]]) -> LapCounter:
    lc = LapCounter()
    for i, (img, speed) in enumerate(frames):
        lc.update(img, speed, i / FPS)
    lc.close()
    return lc


def seq(*parts: tuple[np.ndarray, int]) -> list[tuple[np.ndarray, float]]:
    out: list[tuple[np.ndarray, float]] = []
    for img, n in parts:
        out += [(img, SPEED)] * n
    return out


START = room(1)
OTHER = room(2)
FRAMES_FOR_DMIN = 210  # about 420 units at this speed: a lap's worth of driving away from the start


def test_returning_to_the_start_view_counts_one_lap():
    lc = run(seq((START, 3), (OTHER, FRAMES_FOR_DMIN + 40), (START, 8), (OTHER, 30)))
    assert lc.laps == 1
    assert lc.telemetry.lap_sources == ["view"]
    assert abs(lc.telemetry.lap_frames[0] - (3 + FRAMES_FOR_DMIN + 40 + 4)) <= 8
    d = json.loads(json.dumps(lc.telemetry.to_dict()))
    assert d["laps_completed"] == 1
    assert len(d["lap_frames"]) == 1 and d["lap_sources"] == ["view"]


def test_no_return_counts_nothing():
    lc = run(seq((START, 3), (OTHER, 400)))
    assert lc.laps == 0


def test_start_view_while_stationary_is_not_a_lap():
    lc = LapCounter()
    frames = seq((START, 3), (START, 60), (OTHER, 20))
    for i, (img, speed) in enumerate(frames):
        lc.update(img, 0.0 if i < 60 else speed, i / FPS)
    lc.close()
    assert lc.laps == 0


def test_line_crossing_counts_exactly_at_the_line():
    line_frames = [with_line(OTHER)] * 4
    lc = run(seq((START, 3), (OTHER, FRAMES_FOR_DMIN + 40), (OTHER, 0)) + [(f, SPEED) for f in line_frames] + [(OTHER, SPEED)] * 20)
    assert lc.laps == 1
    assert lc.telemetry.lap_sources == ["line"]


def test_one_frame_glance_of_the_line_is_not_a_lap():
    frames = seq((START, 3), (OTHER, FRAMES_FOR_DMIN + 40)) + [(with_line(OTHER), SPEED)] + [(OTHER, SPEED)] * 20
    assert run(frames).laps == 0


def test_line_and_view_at_the_same_crossing_count_once():
    frames = seq((START, 3), (OTHER, FRAMES_FOR_DMIN + 40))
    frames += [(with_line(START), SPEED)] * 5
    frames += [(START, SPEED)] * 6 + [(OTHER, SPEED)] * 30
    lc = run(frames)
    assert lc.laps == 1


def test_a_second_visit_too_early_is_not_a_lap():
    # first lap at about 400 units; a return at about 60 units after it is too soon for a new lap
    lc = run(seq((START, 3), (OTHER, FRAMES_FOR_DMIN + 40), (START, 6), (OTHER, 6), (START, 6), (OTHER, 30)))
    assert lc.laps == 1


def _band(patch: np.ndarray) -> np.ndarray:
    img = np.full((180, 320, 3), 60, np.uint8)  # dark asphalt
    img[130:164, :] = patch
    return img


def _checker(rows: int = 34, cell: int = 12) -> np.ndarray:
    yy, xx = np.mgrid[0:rows, 0:320]
    on = ((yy // cell) + (xx // cell)) % 2 == 0
    out = np.where(on[..., None], 245, 20).astype(np.uint8)
    return np.repeat(out, 1, axis=2)


def _dashes(rows: int = 34) -> np.ndarray:
    img = np.full((rows, 320, 3), 60, np.uint8)
    img[rows // 2 - 2 : rows // 2 + 2, 150:175] = 245  # one dash across the road, as on the mat
    return img


def _yellow(rows: int = 34) -> np.ndarray:
    img = np.zeros((rows, 320, 3), np.uint8)
    for x in range(0, 320, 40):
        img[:, x : x + 20] = (0, 220, 255)  # yellow in BGR
    return img


def _slanted(rows: int = 34) -> np.ndarray:
    yy, xx = np.mgrid[0:rows, 0:320]
    on = ((xx + 6 * yy) // 12) % 2 == 0  # many white squares in every row, their edges moving row by row
    return np.repeat(np.where(on, 245, 20).astype(np.uint8)[..., None], 3, axis=2)


def _chequer_sightings(patch: np.ndarray) -> list:
    lc = LapCounter()
    for f in range(12):
        lc._chequer_check(_band(patch), f)
    for f in range(12, 22):
        lc._chequer_check(np.full((180, 320, 3), 60, np.uint8), f)
    return [p for p in lc._pending if p[2] == "chequer"]


def test_chequered_strip_counts_as_a_crossing():
    assert len(_chequer_sightings(_checker())) == 1


@pytest.mark.parametrize("patch", [_dashes(), _yellow(), _slanted()], ids=["dashes", "bars", "slanted"])
def test_dashes_bars_and_slanted_stripes_do_not_count(patch):
    assert _chequer_sightings(patch) == []
