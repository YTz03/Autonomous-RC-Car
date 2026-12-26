"""One drive in the simulator, many drives, and which of two results is better."""

from __future__ import annotations

import os
import signal
from collections import deque
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, replace
from multiprocessing import get_context

import cv2

from autonomous_rc_car.core_pipeline.config import ControlConfig, PipelineConfig
from autonomous_rc_car.core_pipeline.contracts import clamp_command
from autonomous_rc_car.driving_controller import DrivingController, real_car
from autonomous_rc_car.fpv_simulator import ROOM_TRACKS, make_simulator
from autonomous_rc_car.fpv_simulator.room_track import LAP_LIMIT_S
from autonomous_rc_car.lane_perception import RoadDetector

TRACKS = tuple(ROOM_TRACKS)
BENCHMARK_SEEDS = range(1, 11)
_STALL_S, _STALL_SHARE = 6.0, 0.01  # less than this share of a lap in this time: the car is stuck
_TRIES = 3  # for one piece of work whose processes keep dying


class TrainingError(Exception):
    """Something the user has to know; the training does not run."""


@dataclass(frozen=True)
class Start:
    track: str
    seed: int  # fixes the small differences of car, camera and run


@dataclass(frozen=True)
class DriveResult:
    track: str
    seed: int
    finished: bool  # one lap within 60 s
    clean: bool  # finished without leaving the road
    lap_time_s: float | None
    exits: int
    mean_offset_m: float  # mean distance from the middle of the road
    error: str | None = None


def starts_for(seeds, tracks=TRACKS) -> list[Start]:
    return [Start(track, int(seed)) for track in tracks for seed in seeds]


def drive(cfg: PipelineConfig, control: ControlConfig, start: Start, max_duration_s: float = LAP_LIMIT_S) -> DriveResult:
    """One lap seen and driven as in a normal run, without video or waiting."""
    try:
        sim = make_simulator(
            replace(cfg.sim, track=start.track, seed=start.seed, max_duration_s=max_duration_s), cfg.car
        )
        detector = RoadDetector(cfg.perception)
        controller = DrivingController(control, real_car(cfg.car))
        seen: deque[tuple[float, float]] = deque([(0.0, 0.0)])  # (time, share of the lap driven)
        while (frame := sim.read()) is not None:
            sim.send(clamp_command(controller.update(detector.process(frame), frame.timestamp_s)))
            now = sim.telemetry()
            if now.laps_completed or now.lane_exits >= 2:
                break
            seen.append((now.elapsed_s, sim.lap_share))
            while seen[1][0] <= now.elapsed_s - _STALL_S:
                seen.popleft()
            if seen[0][0] <= now.elapsed_s - _STALL_S and sim.lap_share - seen[0][1] < _STALL_SHARE:
                break
        end = sim.telemetry()
        finished = end.laps_completed > 0 and end.lap_times_s[0] < LAP_LIMIT_S
        return DriveResult(
            start.track, start.seed, finished, finished and end.lane_exits == 0,
            end.lap_times_s[0] if finished else None, end.lane_exits, end.mean_abs_offset_m,
        )
    except Exception as exc:  # one broken drive must not end a night of training
        return DriveResult(start.track, start.seed, False, False, None, 0, 0.0, f"{type(exc).__name__}: {exc}")


def _setup_worker() -> None:
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # only the main program reacts to Ctrl+C
    os.nice(10)  # the computer stays usable
    cv2.setNumThreads(1)


class Workers:
    """Low priority processes that drive; new ones take over when one of them dies."""

    def __init__(self, at_once: int) -> None:
        self.at_once = at_once
        self._start()

    def _start(self) -> None:
        self._pool = ProcessPoolExecutor(self.at_once, mp_context=get_context("spawn"), initializer=_setup_worker)

    def run(self, jobs: list[tuple]) -> list[DriveResult]:
        for attempt in range(1, _TRIES + 1):
            try:
                # new processes start here: they inherit "Ctrl+C is held back", so none prints a
                # traceback while it is still loading; the main program gets it right afterwards
                mask = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGINT})
                try:
                    futures = [self._pool.submit(drive, *job) for job in jobs]
                finally:
                    signal.pthread_sigmask(signal.SIG_SETMASK, mask)
                return [future.result() for future in futures]
            except BrokenProcessPool:
                self.close()
                self._start()
                if attempt < _TRIES:
                    print(f"A driving process died (out of memory?). Repeating these {len(jobs)} drives.", flush=True)
        raise TrainingError(
            f"The driving processes died {_TRIES} times in a row. A training has saved its progress: "
            "'train --continue' goes on."
        )

    def close(self, at_once_too: bool = False) -> None:
        """End the processes. ``at_once_too``: without finishing the drives they are busy with."""
        if at_once_too:
            for process in list((self._pool._processes or {}).values()):  # no public way to do this
                process.terminate()
        self._pool.shutdown(wait=True, cancel_futures=True)


@contextmanager
def workers(at_once: int):
    """``at_once`` processes that drive; none is left behind, also after Ctrl+C."""
    for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
        os.environ.setdefault(name, "1")
    drivers = Workers(at_once)
    try:
        yield drivers
    except BaseException:
        drivers.close(at_once_too=True)
        raise
    drivers.close()


def measure(
    cfg: PipelineConfig,
    settings: list[ControlConfig],
    starts: list[Start],
    at_once: int = 2,
    *,
    pool: Workers | None = None,
    max_duration_s: float = LAP_LIMIT_S,
) -> list[list[DriveResult]]:
    """Every setting drives every start; one list of results per setting, in the order given."""
    jobs = [(cfg, control, start, max_duration_s) for control in settings for start in starts]
    with nullcontext(pool) if pool else workers(at_once) as drivers:
        results = drivers.run(jobs)
    return [results[i * len(starts) : (i + 1) * len(starts)] for i in range(len(settings))]


def summary(results: list[DriveResult]) -> dict:
    times = [r.lap_time_s for r in results if r.finished]
    offsets = [r.mean_offset_m for r in results if r.error is None]
    return {
        "starts": len(results),
        "finished": len(times),
        "clean": sum(r.clean for r in results),
        "lap_time_s": sum(times) / len(times) if times else None,
        "exits": sum(r.exits for r in results),
        "offset_m": sum(offsets) / len(offsets) if offsets else None,
    }


def common_lap_times(old: list[DriveResult], new: list[DriveResult]) -> tuple[int, float, float] | None:
    """On the starts both finished: how many, and the mean lap time of old and of new."""
    times = {(r.track, r.seed): r.lap_time_s for r in old if r.finished}
    both = [(times[r.track, r.seed], r.lap_time_s) for r in new if r.finished and (r.track, r.seed) in times]
    if not both:
        return None
    old_time, new_time = (sum(column) / len(both) for column in zip(*both))
    return len(both), old_time, new_time


def lost_laps(old: list[DriveResult], new: list[DriveResult]) -> str:
    """The clean and finished laps that new has fewer than old, in words; empty if none."""
    a, b = summary(new), summary(old)
    return " and ".join(
        f"{b[key] - a[key]} {key} lap{'s' if b[key] - a[key] > 1 else ''} ({a[key]} instead of {b[key]} of {a['starts']})"
        for key in ("clean", "finished")
        if a[key] < b[key]
    )


def better(new: list[DriveResult], old: list[DriveResult], new_max_speed: float = 0.0, old_max_speed: float = 0.0) -> bool:
    """Safer before faster: clean laps, finished laps, lap time on the starts both finished, lower top speed."""
    a, b = summary(new), summary(old)
    for count in ("clean", "finished"):
        if a[count] != b[count]:
            return a[count] > b[count]
    common = common_lap_times(old, new)
    if common and common[2] != common[1]:
        return common[2] < common[1]
    return new_max_speed < old_max_speed


def table(results: list[DriveResult]) -> str:
    """A table per track and in total."""
    lines = [f"{'track':<14}{'starts':>7}{'finished':>9}{'clean':>6}{'lap time':>10}{'exits':>6}{'from middle':>12}"]
    tracks = [t for t in TRACKS if any(r.track == t for r in results)]
    for name, part in [(t, [r for r in results if r.track == t]) for t in tracks] + [("total", results)]:
        s = summary(part)
        time = "-" if s["lap_time_s"] is None else f"{s['lap_time_s']:.1f} s"
        offset = "-" if s["offset_m"] is None else f"{s['offset_m']:.3f} m"
        lines.append(f"{name:<14}{s['starts']:>7}{s['finished']:>9}{s['clean']:>6}{time:>10}{s['exits']:>6}{offset:>12}")
    lines += [f"error on {r.track}, start {r.seed}: {r.error}" for r in results if r.error]
    return "\n".join(lines)
