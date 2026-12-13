# Interface Contracts: `004-fpv-simulator`

## 1. `TrackLayout` & `build_track`
Lives in `src/autonomous_rc_car/tracks.py`:
```python
@dataclass(frozen=True)
class TrackLayout:
    name: str
    centerline_xy: np.ndarray
    arc_s: np.ndarray
    total_length_m: float
    lane_width_m: float
    map_canvas: np.ndarray
    px_per_m: float
    origin_xy_m: tuple[float, float]
    start_pose: tuple[float, float, float]

    def project_pose(self, x: float, y: float) -> tuple[float, float, float]:
        """Return (s_arc_m, signed_offset_m, tangent_yaw_rad) for world (x, y)."""

def build_track(
    name: str,
    lane_width_m: float = 0.30,
    style: str = "dark_on_light",
    custom_mat_path: str | None = None,
    custom_mat_width_m: float = 4.0,
) -> TrackLayout: ...
```

## 2. `FpvSimulator` (implements both `FrameSource` and `CommandSink`)
Lives in `src/autonomous_rc_car/sim.py`:
```python
class FpvSimulator:
    def __init__(self, cfg: SimConfig | None = None) -> None: ...

    @property
    def name(self) -> str: ...  # "sim"
    @property
    def fps(self) -> float: ...
    @property
    def size(self) -> tuple[int, int]: ...

    def read(self) -> Frame | None: ...
    def send(self, cmd: DrivingCommand) -> None: ...
    def stop(self) -> None: ...
    def close(self) -> None: ...

    def reset(
        self,
        seed: int | None = None,
        start_offset_m: float = 0.0,
        start_heading_rad: float = 0.0,
    ) -> None: ...
    def telemetry(self) -> RaceTelemetry: ...
    def state(self) -> VehicleState: ...
```
- **Deterministic**: identical `SimConfig` and `seed` produce identical frames, commands, and `RaceTelemetry`.
- **Pipeline-compatible**: `read()` renders the current pose (`None` once `elapsed_s >= max_duration_s` or closed); `send(cmd)` steps physics and telemetry by `1 / fps`.
