# Interface Contracts: `005-car-bridge`

**Updated**: 2026-12-24. All modules live under `src/autonomous_rc_car/car_bridge/`.

## 1. Protocol & Calibration (`src/autonomous_rc_car/car_bridge/protocol.py`)
```python
def parse_base_packet(hex_str: str) -> bytes:
    """Parse hex string into an exact 16-byte base packet (raises ValueError otherwise)."""

def map_wheel_byte(wheel: float, cfg: CarConfig) -> int:
    """Convert Wheel % [0..100] (50=straight) to clamped native steering byte."""

def map_throttle_byte(speed: float, cfg: CarConfig, *, reverse: bool = False) -> int:
    """Convert Speed % [0..100] (0=stop) to clamped native throttle byte (forward or manual reverse)."""

def build_control_packet(cmd: DrivingCommand, cfg: CarConfig) -> bytes:
    """Build 16-byte XOR-checksummed UDP packet for DrivingCommand."""
```

## 2. Live Camera Source (`src/autonomous_rc_car/car_bridge/camera.py`)
Implements `FrameSource` from `autonomous_rc_car.core_pipeline.contracts` with fast TCP reachability pre-check (`<= 1.5 s` before FFmpeg when using default `capture_factory`, or when `tcp_probe` is explicitly passed) and thread-safe `_grab_loop`-owned `cv2.VideoCapture.release()` (`_release_cap_once()` in `finally:`):
```python
def probe_rtsp_tcp(url: str, timeout_s: float = 1.5) -> None:
    """Raise RuntimeError with actionable Local Network / Wi-Fi hint if rtsp:// TCP port is unreachable."""

def check_car_connection(cfg: CarConfig, timeout_s: float = 2.0) -> tuple[bool, str]:
    """Run container TCP + RTSP DESCRIBE check for --check diagnostic mode."""

class CarCameraSource:
    def __init__(
        self,
        cfg: CarConfig | None = None,
        capture_factory: Callable[[str], Any] | None = None,
        tcp_probe: Callable[[str, float], None] | None = None,
    ) -> None: ...

    @property
    def name(self) -> str: ...              # "car"
    @property
    def fps(self) -> float: ...
    @property
    def size(self) -> tuple[int, int]: ...
    @property
    def frames_dropped(self) -> int: ...

    def read(self) -> Frame | None: ...     # Latest unseen frame, or None on close/timeout
    def close(self) -> None: ...            # Signals grabber, joins thread first, releases safely
```

See [001-core-pipeline](../../001-core-pipeline/plan.md), FR-014: `fps` is `car.camera_fps`, not the rate the stream reports, and `frame_index` counts places in the video at that rate, so missing pictures leave gaps.

For `rtsp://` URLs the default capture is `RtspCapture`; if it fails, OpenCV's FFmpeg reader is used.

## 3. Low-Delay RTSP Receiver (`src/autonomous_rc_car/car_bridge/rtsp.py`)
```python
class RtspStream:
    def __init__(self, url: str, timeout_s: float = 2.0) -> None: ...
    def next_picture(self) -> tuple[int, bytes]: ...   # camera timestamp (90 kHz), picture data
    def close(self) -> None: ...

class RtspCapture:                                      # the parts of cv2.VideoCapture that are used
    def __init__(self, url: str, timeout_s: float = 2.0) -> None: ...
    def isOpened(self) -> bool: ...
    def get(self, prop: int) -> float: ...
    def read(self): ...
    def release(self) -> None: ...
    def measure(self, seconds: float) -> tuple[float, Counter]: ...

def describe_streams(url: str, seconds: float = 4.0) -> list[str]: ...   # used by --check-streams
```

## 4. UDP Actuator & Safety (`src/autonomous_rc_car/car_bridge/actuator.py`)
Implements `CommandSink` from `autonomous_rc_car.core_pipeline.contracts` (with 5-packet neutral arming burst on `__init__` when `dry_run=False`):
```python
class RCCarActuator:
    def __init__(self, cfg: CarConfig | None = None, dry_run: bool = False) -> None: ...

    @property
    def dry_run(self) -> bool: ...
    @property
    def packets_sent(self) -> int: ...
    @property
    def watchdog_trips(self) -> int: ...
    @property
    def last_packet(self) -> bytes | None: ...

    def send(self, cmd: DrivingCommand) -> None: ...
    def update_calibration(self, *, steer_trim: int | None = None) -> CarConfig: ...
    def stop(self) -> None: ...              # Immediate NEUTRAL_STOP + stop_burst_count burst; final: send() is ignored afterwards
    def close(self) -> None: ...             # stop() + join heartbeat + close socket
```

## 5. Manual Mode & Reusable Session (`src/autonomous_rc_car/car_bridge/manual.py`)
```python
class ManualDriveSession:
    def __init__(
        self,
        cfg: CarConfig,
        actuator: CommandSink,
        clock: Callable[[], float] | None = None,
    ) -> None: ...

    @property
    def speed_cap_pct(self) -> float: ...
    @property
    def steer_trim(self) -> int: ...
    def effective_config(self) -> CarConfig: ...
    def current_command(self) -> DrivingCommand: ...
    def set_command(self, wheel: float, speed: float, *, reverse: bool = False) -> DrivingCommand: ...
    def set_trim(self, trim: int) -> int: ...
    def adjust_trim(self, visual_step: int) -> int: ...
    def handle_key(self, key: str) -> tuple[bool, DrivingCommand]:
        """Handle 'w','s','a','d','c','+','-','[',']',' ','q'. Returns (should_quit, command).
        ' ' and 'q' both return should_quit=True."""
    def estop(self) -> DrivingCommand: ...
    def tick(self) -> DrivingCommand: ...    # Auto-neutral after manual_idle_timeout_s + actuator.send()
    def close(self) -> None: ...

def run_terminal_manual(
    cfg: PipelineConfig,
    dry_run: bool = False,
    no_camera: bool = False,
    max_duration_s: float | None = None,
) -> int: ...
```
