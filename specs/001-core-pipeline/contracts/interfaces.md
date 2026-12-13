# Interface Contracts: `001-core-pipeline`

All public contracts live in `src/autonomous_rc_car/contracts.py` so future features (`002`–`007`) plug into `Pipeline` without modifying core loop code.

## 1. `FrameSource` (Input Contract)
```python
class FrameSource(Protocol):
    @property
    def name(self) -> str: ...        # e.g. "video", "sim", "car"
    @property
    def fps(self) -> float: ...       # nominal FPS (> 0, or <= 0 triggers fallback)
    @property
    def size(self) -> tuple[int, int]: ...  # (width, height) in pixels

    def read(self) -> Frame | None: ...     # next Frame, or None on end-of-stream
    def close(self) -> None: ...            # idempotent resource cleanup
```
- **Provided in `001`**: `VideoFileSource(path: str | Path, realtime: bool = False, default_fps: float = 30.0)`
  - Validates file existence, readability, and `frame_count > 0` (or at least 1 decodable frame) on open/init; raises `ValueError` / `FileNotFoundError` before any run folder is created.
  - Exposes `fps_fallback_used: bool` (`True` when raw video FPS `<= 0` triggered `default_fps`).
  - Emits `Frame(image, frame_index=k, timestamp_s=k / effective_fps)` for `k = 0, 1, ...`.

## 2. `CommandSink` (Output Contract)
```python
class CommandSink(Protocol):
    def send(self, cmd: DrivingCommand) -> None: ...
    def stop(self) -> None: ...       # MUST emit/apply neutral stop (wheel=50.0, speed=0.0)
    def close(self) -> None: ...      # idempotent cleanup
```
- **Provided in `001`**: `NullCommandSink` — records `last_command` and `history` (useful in tests and offline video mode).

## 3. Pluggable Stage Contracts
```python
class PerceptionStage(Protocol):
    def process(self, frame: Frame) -> LanePerceptionResult: ...

class ControlStage(Protocol):
    def update(self, perception: LanePerceptionResult, timestamp_s: float) -> DrivingCommand: ...

class OverlayStage(Protocol):
    def render(self, frame: Frame, perception: LanePerceptionResult, cmd: DrivingCommand) -> np.ndarray: ...
```
- **Default standalone stages provided in `001`**:
  - `PassThroughPerception`: returns `LanePerceptionResult(valid=False, confidence=0.0)`.
  - `NeutralController`: returns `DrivingCommand(wheel=50.0, speed=0.0, state="NEUTRAL")`.
  - `PassThroughOverlay`: returns a copy of `frame.image` unmodified.

## 4. `RunRecorder` Contract
```python
class RunRecorder:
    def __init__(self, run_dir: Path, fps: float, size: tuple[int, int], config_snapshot: dict[str, Any]): ...
    def write_frame(self, frame: Frame, overlay_image: np.ndarray, cmd: DrivingCommand) -> None: ...
    def record_skipped_frame(self, frame: Frame) -> None: ...  # repeats last cmd for FR-010 parity
    def close(self, summary: RunSummary) -> None: ...          # idempotent flush & meta.json write
```

## 5. `Pipeline` Orchestrator
```python
class Pipeline:
    def __init__(
        self,
        source: FrameSource,
        sink: CommandSink,
        perception: PerceptionStage | None = None,
        control: ControlStage | None = None,
        overlay: OverlayStage | None = None,
        recorder: RunRecorder | None = None,
        max_duration_s: float | None = None,
        default_fps: float = 30.0,
    ): ...

    def run(self, stop_event: threading.Event | None = None) -> RunSummary: ...
```
- Resolves `effective_fps = source.fps if source.fps > 0 else default_fps` and `fps_fallback_used = bool(getattr(source, "fps_fallback_used", False) or source.fps <= 0)`.
- **Startup order**: CLI/callers MUST validate config and open `FrameSource` **before** instantiating `RunRecorder` so unreadable/empty videos never create empty run directories.
- Guarantees `sink.stop()` (with `wheel=50.0, speed=0.0`), `source.close()`, and `recorder.close(summary)` in a `finally` block regardless of normal EOF, `max_duration_s` limit, `stop_event`, or stage exception.
