# Implementation Plan: Real RC Car Wi-Fi Bridge, Safety Layer & Manual Mode

**Branch**: `005-car-bridge` | **Date**: 2026-12-16 | **Updated**: 2026-12-24 | **Spec**: [spec.md](./spec.md)
**Status**: Implemented; open items are in [tasks.md](./tasks.md).
**Input**: Feature specification from `specs/005-car-bridge/spec.md`

## Summary

The `car_bridge/` subpackage connects the pipeline to the Wi-Fi FPV car (`naomital/my-car-control`): video from `rtsp://172.16.11.1/live/ch00_1` and 16-byte XOR-checksummed UDP commands to `172.16.11.1:23458`, directly from Docker with no host scripts. It has a low-delay RTSP receiver with an OpenCV fallback, a latest-frame camera source, a sender with arming, heartbeat, watchdog, stop burst and dry-run, a manual mode shared with the web app, the `--check` and `--check-streams` commands and the `./drive.sh` launcher.

## Change of 2026-12-24: a stop is final

**Goal**: FR-016 and SC-009. After E-STOP, Stop or any other end of a run, the car gets only stop commands until driving is started again.

**Cause before**: `stop()` sent its stop commands for about 0.45 s while holding a lock. A driving command from the picture still being worked on waited for that lock and was sent right after. In the trial this happened in 14 of 20 stops.

**Design**

| File | Change |
|---|---|
| `car_bridge/actuator.py` | `stop()` marks the sender as finished before it waits for the lock. `send()` checks the mark while holding the lock and drops the command. Nothing clears the mark: every start already creates a new sender. |
| `car_bridge/manual.py` | `Space` returns "quit" like `Q`, so terminal manual mode ends. After `estop()` the session ignores keys and commands. Keys still waiting in the terminal are thrown away on exit. |
| `core_pipeline/contracts.py` | The description of `CommandSink.stop()` says that it is final for the car. |
| `web_app/session.py` | A run that ends late, for example with a frozen camera, only clears its own record, never that of a newer run. Before, E-STOP could miss the newer run. |

E-STOP and Stop in the web app already ended the session, and both go through `RCCarActuator.stop()`. The watchdog does not call `stop()`, so a run can still go on after a short delay.

**Tests**: 50 stops at different moments with a stand-in receiver for the car (0 driving commands after the first stop, first stop under 0.2 s); a new sender can drive again; the watchdog still recovers; `Space` quits and nothing drives after it; an old run that ends late leaves the new one alone.

**Risk**: code that calls `stop()` and then wants to drive on with the same sender would no longer work. No such code exists in `src/`.

The camera also changes, for the video speed: see [001-core-pipeline](../001-core-pipeline/plan.md).

## Technical Context

**Language/Version**: Python 3.11+ inside Docker (managed via `uv` + `pyproject.toml` + `uv.lock` in `/opt/venv`); a short `bash` wrapper for `./drive.sh` (zero host Python)
**Primary Dependencies**: `opencv-python` (FFmpeg decoding), Python stdlib (`socket`, `threading`, `urllib.parse`, `termios`, `tty`, `select`, `time`), `PyYAML` (via `core_pipeline.config`)
**Storage**: YAML configuration (`config/default.yaml` `car:` section) + `core_pipeline` run recordings (`raw.mp4`, `overlay.mp4`, `log.csv`, `meta.json`)
**Testing**: `pytest` + `pytest-cov` inside `autonomous-rc-car` Docker container (offline unit, stand-in camera and local loopback tests) + `./drive.sh` smoke checks
**Target Platform**: `autonomous-rc-car` Linux Docker container (headless, no X11/GUI; TTY cbreak for `--manual`; macOS Local Network permission enabled on macOS 15+ Docker Desktop)
**Project Type**: Modular Python subpackage under `src/autonomous_rc_car/car_bridge/` + thin bash launcher
**Performance Goals**: `>= 30 FPS` pipeline processing (`SC-006`), `20 Hz` steady UDP heartbeat, latest-frame camera overwrite (zero frame queue buildup), `<= 2.0 s` unreachable/refused RTSP fail-fast, `< 3.0 s` deadlock-free `close()`
**Constraints**: Zero host Python scripts or packages; complete UDP radio silence under `--dry-run` (including 0 arming packets); 5-packet neutral arming burst on live startup; `10×` neutral-stop burst on `stop()`, `close()`, `Ctrl+C`, stream loss, or watchdog timeout; manual input refused during autonomous runs
**Scale/Scope**: 5 modules in `car_bridge/`, `car:` settings in `core_pipeline/config.py`, flags in `cli.py`, and `drive.sh`

## Constitution Check

- **I. Container-Only:** PASS. All Python runs in Docker; the host only needs `drive.sh`.
- **II. Source-Agnostic Core:** PASS. The camera and sender implement the pipeline contracts; perception and controller are the same as for the simulator.
- **III. Real-Time & Contracts:** PASS. `Wheel = 50%` is straight, autonomous speed is forward only, recordings stay 1:1.
- **IV. Safety & Fail-Safe:** PASS. Arming, watchdog, stream-loss stop, final stop with stop burst, dry-run silence.
- **V. KISS:** PASS. Settings in one `car:` section; the own RTSP receiver is justified below.
- **VII. Verification:** Offline tests pass. The full steering range works on the real car (owner's check, 2026-12-26).

## Project Structure

### Documentation (this feature)

```text
specs/005-car-bridge/
├── spec.md, plan.md, research.md, data-model.md, quickstart.md, tasks.md
├── contracts/        # interfaces.md, config_and_cli.md
└── checklists/       # requirements.md
```

### Source Code (repository root)

```text
drive.sh                       # Docker wrapper
config/default.yaml            # car: section
src/autonomous_rc_car/
├── cli.py                     # --source car, --dry-run, --manual, --no-camera, --stream-url, --check, --check-streams
├── core_pipeline/
│   ├── config.py              # CarConfig
│   └── recorder.py            # run recording, encoded in a background thread
└── car_bridge/
    ├── protocol.py            # packet bytes and calibration
    ├── rtsp.py                # low-delay RTSP receiver, stream measuring
    ├── camera.py              # CarCameraSource, probe and check
    ├── actuator.py            # RCCarActuator
    └── manual.py              # ManualDriveSession, terminal mode
tests/
├── unit/                      # test_car_bridge.py, test_rtsp.py, test_config.py, test_recorder.py
└── integration/               # test_car_loopback.py
```

**Structure Decision**: Keep all car hardware, safety and manual driving code in `car_bridge/`.

## Complexity Tracking

| Choice | Why needed | Simpler option rejected because |
|---|---|---|
| Own small RTSP receiver (`rtsp.py`) | FFmpeg's reader knows a picture is complete only when the next one starts, one frame interval late | Only the OpenCV reader; it is kept as the fallback |
