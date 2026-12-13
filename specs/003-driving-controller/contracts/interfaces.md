# Interface Contracts: `003-driving-controller`

## 1. `DrivingController` (implements `ControlStage`)
Lives in `src/autonomous_rc_car/controller.py`:
```python
class DrivingController:
    def __init__(self, cfg: ControlConfig | None = None) -> None: ...
    def update(self, perception: LanePerceptionResult, timestamp_s: float) -> DrivingCommand: ...
    def reset(self) -> None: ...
```
- **Source-agnostic**: inspects only `LanePerceptionResult` and `timestamp_s` (never source type or track layout).
- **Steering convention**: `0.0%` = full left, `50.0%` = straight, `100.0%` = full right (`+offset_m` / `+heading_rad` / `+curvature` steer left `< 50%`).
- **Fail-safe guarantee**: returns `DrivingCommand(wheel=50.0, speed=0.0, state="FAILSAFE_STOP")` immediately when `perception.valid` is `False`, `perception.confidence < cfg.min_confidence`, or any perception input or `timestamp_s` is non-finite (`NaN`/`inf`), resetting smoothed state for clean ramp-up on recovery.
- **Resettable**: `reset()` clears `_prev_wheel`, `_prev_speed`, `_last_timestamp_s`, and `_state`.

## 2. `LaneOverlayRenderer` Gate 2a Controls Update
Lives in `src/autonomous_rc_car/overlay.py`:
```python
class LaneOverlayRenderer:
    def __init__(self, debug_overlay: bool = False, show_controls: bool = True) -> None: ...
    def render(
        self,
        frame: Frame,
        perception: LanePerceptionResult,
        cmd: DrivingCommand,
    ) -> np.ndarray: ...
```
- Preserves bright yellow center line (`BGR (0, 255, 255)`) and input frame immutability.
- When `show_controls=True` (default): draws a clean semi-transparent dark top-left corner card with `Wheel: XX%` and `Speed: YY%` (`XX`, `YY` formatted as rounded integers, e.g., `Wheel: 50%`, `Speed: 65%`).
- When `debug_overlay=True`: positions the diagnostic perception/state HUD cleanly below the controls card and includes `cmd.state` (`DRIVING` / `CAUTION` / `FAILSAFE_STOP`).
