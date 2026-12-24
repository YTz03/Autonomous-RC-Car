# Interface Contracts: Core Pipeline

Code: `src/autonomous_rc_car/core_pipeline/`.

## 1. Source and command receiver (`contracts.py`)

```python
class FrameSource(Protocol):
    name: str                      # "video", "sim", "car"   (properties)
    fps: float
    size: tuple[int, int]          # (width, height)
    def read(self) -> Frame | None: ...
    def close(self) -> None: ...

class CommandSink(Protocol):
    def send(self, cmd: DrivingCommand) -> None: ...
    def stop(self) -> None: ...    # neutral stop
    def close(self) -> None: ...
```

- `VideoFileSource(path, realtime=False, default_fps=30.0)` (`sources.py`): raises on a missing or unreadable file, offers `fps_fallback_used`, times are `frame_index / fps`.
- `NullCommandSink`: keeps `last_command`, `history`, `stopped`, `closed`.
- A source may offer `keep_up(clock_s)` (the simulator does): pictures already too late are then skipped, leaving gaps in `frame_index`.

## 2. Stages

```python
PerceptionStage.process(frame) -> LanePerceptionResult
ControlStage.update(perception, timestamp_s) -> DrivingCommand
OverlayStage.render(frame, perception, cmd) -> np.ndarray
```

Defaults: `PassThroughPerception` (invalid result), `NeutralController` (50, 0, `NEUTRAL`), `PassThroughOverlay` (copy of the picture).

## 3. `RunRecorder` (`recorder.py`)

```python
make_unique_run_dir(runs_dir, source_name, now=None, *, include_timestamp=True) -> Path

RunRecorder(run_dir, fps, size, config_snapshot, extra_meta_provider=None,
            topdown_provider=None, topdown_size=(640, 480))
    .write_frame(frame, overlay_image, cmd)  # fills gaps in frame_index
    .close(summary, extra_meta=None) # waits for the writer; safe to call twice
```

Pictures are encoded in a second thread fed by a queue of 60. If writing fails, the next `write_frame` raises `RuntimeError`.

## 4. `Pipeline` (`pipeline.py`)

```python
Pipeline(source, sink, perception=None, control=None, overlay=None, recorder=None,
         max_duration_s=None, default_fps=30.0, frame_callback=None, realtime_fps=None)
    .run(stop_event=None) -> RunSummary
```

- `frame_callback(vis, frame, perception, cmd)` is called per picture; its errors are ignored.
- `realtime_fps` paces the loop (web runs of video or simulator); with a `keep_up` source it keeps the run with the clock.
- Gaps in `frame_index` are filled in the recording with the previous picture (without overlay) and the previous command. The recorder does this itself; the simulator and the real camera leave such gaps (FR-014).
- At the end, always: `sink.stop()`, `source.close()`, `recorder.close(summary)`. An error is raised again afterwards.
- The caller opens the source before creating the recorder, so a bad input leaves no folder.
