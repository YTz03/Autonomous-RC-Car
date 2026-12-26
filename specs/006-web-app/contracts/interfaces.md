# Interface Contracts: `006-web-app`

Under `src/autonomous_rc_car/web_app/`.

## 1. Pipeline hook (`core_pipeline/pipeline.py`)

```python
Pipeline(..., frame_callback=None, realtime_fps=None)
```

`frame_callback(vis, frame, perception_result, command)` runs after each picture; its errors are ignored. `realtime_fps` paces the loop to the clock; a source with `keep_up()` is told the clock time.

## 2. `FrameBroadcaster`

```python
FrameBroadcaster(jpeg_quality=80)
publish_bgr(image) / publish_jpeg(data)
latest() -> (seq, jpeg | None)
wait_next(last_seq, timeout_s=1.0) -> (seq, jpeg | None)
mjpeg_stream(stop_event=None, *, max_frames=None) -> Iterator[bytes]
```

## 3. `ConfigStore`

```python
ConfigStore(default_path="config/default.yaml")
load_effective(*, cli_overrides=None, perception_overrides=None, control_overrides=None,
               sim_overrides=None, car_overrides=None) -> PipelineConfig
get_tunable_dict() / update_session(updates) / save_to_yaml() / reset_session()
```

## 4. `RunsStore`

```python
ALLOWED_RUN_FILES = {"raw.mp4", "overlay.mp4", "topdown.mp4", "log.csv", "meta.json"}
RunsStore(runs_dir="runs")
list_runs() -> list[dict]
resolve_artifact(run_id, filename) -> Path
```

## 5. `SessionManager` (`SessionConflictError` means 409)

```python
SessionManager(config_store=None, broadcaster=None, runs_store=None, map_broadcaster=None,
               actuator_factory=None, camera_factory=None, car_check_fn=None)
snapshot() / subscribe_events() / unsubscribe_events(q) / check_car()
start_autonomous(req) / start_manual(*, dry_run=False, no_camera=False)
send_manual_input(wheel, speed, *, reverse=False)
set_manual_trim(steer_trim) / set_manual_speed_cap(speed_cap_pct)
update_config(updates) / save_config() / reset_config()
stop() / estop() / close()
```

`stop()` and `estop()` are final for the running session: no driving command follows until `start_autonomous` or `start_manual` ([005-car-bridge](../../005-car-bridge/spec.md) FR-016). `camera_factory` takes only the car settings.

## 6. Server

```python
create_app(session_manager=None, *, runs_dir="runs", videos_dir="tests/data/videos",
           config_path="config/default.yaml") -> Flask
run_web_server(host="0.0.0.0", port=8000) -> int
```
