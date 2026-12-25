# Interface Contracts: `002-lane-perception`

**Updated**: 2026-12-25. Code lives in `src/autonomous_rc_car/lane_perception/`. Fields are in [data-model.md](../data-model.md).

## 1. `RoadDetector` (a `PerceptionStage`)

```python
class RoadDetector:
    def __init__(self, cfg: PerceptionConfig | None = None) -> None: ...
    def process(self, frame: Frame) -> LanePerceptionResult: ...
    def reset(self) -> None: ...
```

- Reads only `frame.image` and `frame.timestamp_s`.
- Keeps state between pictures; use `reset()` before a new drive.
- Left is positive for offset, heading, curvature and turn rate.

## 2. `LaneOverlayRenderer` (an `OverlayStage`)

```python
class LaneOverlayRenderer:
    def __init__(self, debug_overlay: bool = False, show_controls: bool = True, source: str | None = None) -> None: ...
    def render(self, frame: Frame, perception: LanePerceptionResult, cmd: DrivingCommand) -> np.ndarray: ...
```

- Returns a new picture; the input is not changed.
- When valid: a yellow center line, and red edge lines for those in view.
- In the states `EDGES` and `MEMORY` the center line is remembered and is drawn dashed, in the same yellow.
- `show_controls`: the `Wheel`/`Speed` box (see [003-driving-controller](../../003-driving-controller/spec.md)).
- `debug_overlay`: one text line with command state, detector state, confidence, offset and curvature.
- `source`: `sim`, `car` or `video` adds `SIMULATOR`, `REAL CAR` or `RECORDING`.

## 3. `LapCounter`

```python
class LapCounter:
    def update(self, image_bgr: np.ndarray, speed_pct: float, timestamp_s: float) -> int: ...
    def close(self) -> None: ...          # finish an open line or view at the end of a run
    @property
    def laps(self) -> int: ...
    telemetry: LapTelemetry
```

- The counter arms only after the car has been away from the start view for 90 pictures.
- Crossings closer than 60 pictures are one lap.
- A later lap must come at 75-125% of the previous lap's distance.
