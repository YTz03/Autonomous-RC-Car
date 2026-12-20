# Interface Contracts: `006-web-app`

All web modules live under `src/autonomous_rc_car/web_app/`.

## 1. Pipeline Hook (`src/autonomous_rc_car/core_pipeline/pipeline.py`)
Backwards-compatible optional parameters added to `Pipeline.__init__()`:
```python
class Pipeline:
    def __init__(
        self,
        ...,
        frame_callback: Callable[[np.ndarray, Frame, LanePerceptionResult, DrivingCommand], None] | None = None,
        realtime_fps: float | None = None,
    ) -> None: ...
```
- `frame_callback` is invoked after `overlay.render(...)` on every processed frame; exceptions inside it never crash the driving loop (or only telemetry/broadcaster consumes it).
- `realtime_fps` (when `> 0`) paces loop iterations to wall-clock `1.0 / realtime_fps` so `sim` and `video` streams play smoothly in the browser without affecting unthrottled CLI/test runs (`realtime_fps=None`).

## 2. Live Frame Broadcaster (`src/autonomous_rc_car/web_app/broadcaster.py`)
```python
class FrameBroadcaster:
    def __init__(self, jpeg_quality: int = 80) -> None: ...

    def publish_bgr(self, image: np.ndarray) -> None:
        """Encode BGR/RGB frame to JPEG and update latest-frame slot (non-blocking)."""

    def publish_jpeg(self, jpeg_bytes: bytes) -> None:
        """Directly publish pre-encoded JPEG bytes."""

    def latest(self) -> tuple[int, bytes | None]: ...

    def wait_next(self, last_seq: int, timeout_s: float = 1.0) -> tuple[int, bytes | None]:
        """Wait up to timeout_s for sequence > last_seq."""

    def mjpeg_stream(self, stop_event: threading.Event | None = None) -> Iterator[bytes]:
        """Yield multipart/x-mixed-replace MJPEG chunks with idle placeholder fallback."""
```

## 3. Session-Only Config & Atomic Save (`src/autonomous_rc_car/web_app/config_store.py`)
```python
class ConfigStore:
    def __init__(self, default_path: Path = Path("config/default.yaml")) -> None: ...

    def load_effective(self) -> PipelineConfig:
        """Return validated PipelineConfig with current session-only overrides applied."""

    def get_tunable_dict(self) -> dict[str, Any]: ...

    def update_session(self, updates: dict[str, Any]) -> PipelineConfig:
        """Validate and apply session-only overrides (raises ConfigError on invalid values)."""

    def save_to_yaml(self) -> Path:
        """Atomically persist current validated tunable values to config/default.yaml."""

    def reset_session(self) -> PipelineConfig:
        """Discard session-only overrides and reload from config/default.yaml."""
```

## 4. Recorded Runs Browser (`src/autonomous_rc_car/web_app/runs_store.py`)
```python
ALLOWED_RUN_FILES = frozenset({"raw.mp4", "overlay.mp4", "topdown.mp4", "log.csv", "meta.json"})

class RunsStore:
    def __init__(self, runs_dir: Path = Path("runs")) -> None: ...

    def list_runs(self) -> list[dict[str, Any]]:
        """List completed runs sorted newest-first with metadata summaries."""

    def resolve_artifact(self, run_id: str, filename: str) -> Path:
        """Validate run_id & filename against ALLOWED_RUN_FILES and path traversal; return safe Path."""
```

## 5. Session Manager (`src/autonomous_rc_car/web_app/session.py`)
```python
class SessionConflictError(RuntimeError):
    """Raised on locked mode transitions or manual inputs during AUTONOMOUS (HTTP 409)."""

class SessionManager:
    def __init__(
        self,
        config_store: ConfigStore | None = None,
        broadcaster: FrameBroadcaster | None = None,
        runs_store: RunsStore | None = None,
        actuator_factory: Callable[[CarConfig, bool], CommandSink] | None = None,
        camera_factory: Callable[[CarConfig, float], FrameSource] | None = None,
        car_check_fn: Callable[[CarConfig], tuple[bool, str]] | None = None,
    ) -> None: ...

    def snapshot(self) -> dict[str, Any]: ...
    def subscribe_events(self) -> queue.Queue[dict[str, Any]]: ...
    def unsubscribe_events(self, q: queue.Queue[dict[str, Any]]) -> None: ...
    def check_car(self) -> tuple[bool, str]: ...
    def start_autonomous(self, req: dict[str, Any]) -> dict[str, Any]: ...
    def start_manual(self, *, dry_run: bool = False, no_camera: bool = False) -> dict[str, Any]: ...
    def send_manual_input(self, wheel: float, speed: float, *, reverse: bool = False) -> dict[str, Any]: ...
    def set_manual_trim(self, steer_trim: int) -> dict[str, Any]: ...
    def set_manual_speed_cap(self, speed_cap_pct: float) -> dict[str, Any]: ...
    def stop(self) -> dict[str, Any]: ...
    def estop(self) -> dict[str, Any]: ...
    def close(self) -> None: ...
```

## 6. Flask App Factory (`src/autonomous_rc_car/web_app/server.py`)
```python
def create_app(
    session_manager: SessionManager | None = None,
    *,
    runs_dir: Path = Path("runs"),
    videos_dir: Path = Path("data/videos"),
    config_path: Path = Path("config/default.yaml"),
) -> Flask: ...

def run_web_server(host: str = "0.0.0.0", port: int = 8000) -> int: ...
```
