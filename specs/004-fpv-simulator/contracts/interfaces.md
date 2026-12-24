# Interface Contracts: `004-fpv-simulator`

All under `src/autonomous_rc_car/fpv_simulator/`.

## 1. Building a simulator

```python
def make_simulator(sim: SimConfig, car: CarConfig | None = None, *, draw_ahead: bool = False) -> RoomTrackSimulator
ROOM_TRACKS  # track name -> (asset folder, +1 or -1 direction)
```

## 2. `RoomTrackSimulator` (`FrameSource` and `CommandSink`)

```python
name -> "sim"      fps -> 24.8      size -> (width, height)
skipped: int                       # pictures passed over to keep real time

read() -> Frame | None             # None after close() or max_duration_s
send(cmd: DrivingCommand) -> None  # take the command and drive to the next picture
keep_up(clock_s: float) -> None    # clock time since the start; late pictures are not drawn
stop() -> None                     # car stands, waiting commands are dropped
close() -> None
reset(seed=None, start_offset_m=0.0, start_heading_rad=0.0, start_ahead_m=0.0) -> None
state() -> VehicleState
telemetry() -> RaceTelemetry
render_topdown(size=(640, 480)) -> np.ndarray
```

Same settings, seed and commands give the same pictures and telemetry when `keep_up` is not used.

## 3. `RoomScene`

```python
RoomScene(track: str, width: int, height: int)   # track is the asset folder: "white" or "pink"
render(x, z, heading, pitch=0.0, roll=0.0, motion=(0.0, 0.0), samples=3) -> np.ndarray
```

## 4. Telemetry

`VehicleState` and `RaceTelemetry` (`to_dict()`) are in `telemetry.py`; see [data-model.md](../data-model.md).
