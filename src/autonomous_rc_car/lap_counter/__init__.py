"""Count laps on a real track, from the camera picture alone.

Two checks run on every frame and agree or disagree on each crossing of the start:

* the start line, a blue band across the road (white board), which gives the exact frame;
* the start view, the room seen from the start, which works on tracks with no line.

A lap counts once. Candidates closer than ``MERGE_FRAMES`` are the same crossing, and a
new lap needs about the distance of the previous one (the distance is the integral of the
commanded speed, so it is a trigger only and never the lap length).
"""

from autonomous_rc_car.lap_counter.counter import LapCounter, LapTelemetry

__all__ = ["LapCounter", "LapTelemetry"]
