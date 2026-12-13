# Interface Contracts: `002-lane-perception`

## 1. `LaneDetector` (implements `PerceptionStage`)
Lives in `src/autonomous_rc_car/perception.py`:
```python
class LaneDetector:
    def __init__(self, cfg: PerceptionConfig | None = None) -> None: ...
    def process(self, frame: Frame) -> LanePerceptionResult: ...
    def reset(self) -> None: ...
```
- **Source-agnostic**: inspects only `frame.image` (never source type or file paths).
- **Resolution-agnostic**: scales internal processing to `(cfg.proc_width, cfg.proc_height)` and returns `center_line_px` (24-point continuous curve from the bottom of the frame strictly up to the observed road span, zero off-road hooks) and optional `debug_info` pixel coordinates mapped back to the exact `(W, H)` of `frame.image`.
- **Resettable**: `reset()` clears temporal smoothing, hold state, polarity hysteresis, and triplet-locked road-width adaptation.
- **Sign conventions**: `+offset_m` = lane center is left of car; `+heading_rad` = lane points left; `+curvature` = left turn.

## 2. `LaneOverlayRenderer` (implements `OverlayStage`)
Lives in `src/autonomous_rc_car/overlay.py`:
```python
class LaneOverlayRenderer:
    def __init__(self, debug_overlay: bool = False) -> None: ...
    def render(
        self,
        frame: Frame,
        perception: LanePerceptionResult,
        cmd: DrivingCommand,
    ) -> np.ndarray: ...
```
- Returns a new BGR `uint8` image of the exact shape of `frame.image` (never mutates `frame.image`).
- When `perception.valid` is `True` and `perception.center_line_px` has `>= 2` points, draws a bright yellow polyline (`BGR (0, 255, 255)`) connecting `center_line_px`.
- When `debug_overlay=True`: additionally draws optional `left_line_px`/`right_line_px`, `roi_polygon_px`, and `Conf / State / Polarity` status text.
