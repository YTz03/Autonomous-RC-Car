# Implementation Plan: Real RC Car Wi-Fi Bridge, Safety Layer & Manual Mode

**Branch**: `005-car-bridge` | **Date**: 2026-12-16 | **Spec**: [spec.md](./spec.md)
**Input**: Feature specification from `/workspace/specs/005-car-bridge/spec.md`

## Summary

Implement the pure-Docker `src/autonomous_rc_car/car_bridge/` subpackage (`protocol.py`, `camera.py`, `actuator.py`, `manual.py`), CLI flags (`--source car`, `--dry-run`, `--manual`, `--no-camera`, `--stream-url`, `--check`), and a thin ~25-line `./drive.sh` shortcut for the physical Wi-Fi FPV RC car (`naomital/my-car-control`: direct `rtsp://172.16.11.1/live/ch00_1` + 16-byte XOR-checksum UDP `172.16.11.1:23458`). Because macOS Local Network permission enables direct container TCP `554` cleanly (`111` → `0`, `RTSP/1.0 200 OK`), zero host-side relay scripts or host Python packages are needed. Includes fast TCP reachability diagnostics (`<= 1.5 s` distinguishing Local Network refusal vs Wi-Fi timeout), latest-frame RTSP capture (`TCP→UDP` probing, `>= 5 s` cold start, `1.5 s` stall timeout, thread-safe `_grab_loop`-owned `VideoCapture.release()`), `20 Hz` UDP heartbeat with 5-packet startup neutral arming, `0.30 s` watchdog, `10×` neutral-stop burst, `--dry-run` UDP radio silence, validated `car:` YAML calibration (`steer_trim: -21`, `manual_idle_timeout_s: 0.45`), and reusable `ManualDriveSession` + POSIX terminal manual mode ready for `006-web-app`.

## Technical Context

**Language/Version**: Python 3.11+ inside Docker (managed via `uv` + `pyproject.toml` + `uv.lock` in `/opt/venv`); ~25-line POSIX `bash` wrapper for `./drive.sh` (zero host Python)
**Primary Dependencies**: `opencv-python` (`cv2.VideoCapture` FFmpeg/RTSP), Python stdlib (`socket`, `threading`, `urllib.parse`, `termios`, `tty`, `select`, `time`), `PyYAML` (via `core_pipeline.config`)
**Storage**: YAML configuration (`config/default.yaml` `car:` section) + `core_pipeline` run recordings (`raw.mp4`, `overlay.mp4`, `log.csv`, `meta.json`)
**Testing**: `pytest` + `pytest-cov` inside `autonomous-rc-car` Docker container (offline unit + mock-capture/local-UDP-loopback integration tests) + `./drive.sh` smoke checks
**Target Platform**: `autonomous-rc-car` Linux Docker container (headless, no X11/GUI; TTY cbreak for `--manual`; macOS Local Network permission enabled on macOS 15+ Docker Desktop)
**Project Type**: Modular Python subpackage under `src/autonomous_rc_car/car_bridge/` + thin bash launcher
**Performance Goals**: `>= 30 FPS` pipeline processing (`SC-006`), `20 Hz` steady UDP heartbeat, latest-frame camera overwrite (zero frame queue buildup), `<= 2.0 s` unreachable/refused RTSP fail-fast, `< 3.0 s` deadlock-free `close()`
**Constraints**: Zero host Python scripts or packages; complete UDP radio silence under `--dry-run` (including 0 arming packets); 5-packet neutral arming burst on live startup; `10×` neutral-stop burst on `stop()`, `close()`, `Ctrl+C`, stream loss, or watchdog timeout; manual mode strictly excluded during autonomous runs; backwards-compatible with all `001`–`004` tests
**Scale/Scope**: 4 modules in `car_bridge/`, targeted updates (`core_pipeline/config.py`, `core_pipeline/__init__.py`, `cli.py`, `__init__.py`, `config/default.yaml`), thin `drive.sh` wrapper, 2 test files (`test_car_bridge.py`, `test_car_loopback.py`), and `CarConfig` validation tests in `test_config.py`

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

- **I. Container-Only & Reproducible Environment:** PASS — 100% of Python code, dependencies, pipeline execution, and `pytest` runs execute inside `autonomous-rc-car` Docker (`/opt/venv`). Zero host-installed Python scripts or packages.
- **II. Source-Agnostic Autonomous Core:** PASS — `CarCameraSource` implements `FrameSource` and `RCCarActuator` implements `CommandSink`; `lane_perception` (`002`) and `driving_controller` (`003`) run unchanged.
- **III. Real-Time Autonomy & Assignment Contracts:** PASS — Autonomous `--source car` runs with zero human in the loop, `Wheel=50%` straight / forward `Speed`, and 1:1 `raw.mp4`/`overlay.mp4`/`log.csv`/`meta.json` recording; `--manual` is strictly separate.
- **IV. Safety & Fail-Safe Operation:** PASS — Enforces 5-packet neutral arming, `0.30 s` watchdog, stream-loss timeout, `10×` repeated neutral-stop burst on `stop()`/`Ctrl+C`/errors, thread-safe capture shutdown, and complete UDP radio silence under `--dry-run`.
- **V. KISS & Student Accessibility:** PASS — Simple 4-file `car_bridge/` package, all 20 hardware/calibration knobs in `config/default.yaml` (`car:`), built-in `--check` diagnostic, thin `./drive.sh` shortcut, and clean `ManualDriveSession` reusable by `006-web-app`.
- **VII. Verification Before Advancement (test-verified per feature):** PASS — Comprehensive offline unit tests (packet bytes, calibration, TCP pre-check + `--check`, real `VideoCapture` close, watchdog, burst, dry-run, manual auto-stop + reverse + live `[`/`]` trim) + local loopback integration tests inside Docker.
- **Fixed Constraints (`src/autonomous_rc_car/<component>/`, `v1.5.0`):** PASS — Lives cleanly under `src/autonomous_rc_car/car_bridge/`.

*Post-Phase 1 re-check:* All gates remain PASS; `core_pipeline.config` validates `CarConfig` cleanly upfront without affecting `video` or `sim` runs.

## Project Structure

### Documentation (this feature)

```text
specs/005-car-bridge/
├── plan.md              # This file (/speckit-plan command output)
├── research.md          # Phase 0 output
├── data-model.md        # Phase 1 output
├── quickstart.md        # Phase 1 output
├── contracts/           # Phase 1 output
│   ├── interfaces.md    # protocol, camera, actuator & manual contracts
│   └── config_and_cli.md # car: YAML schema, CLI flags (--check) & drive.sh
└── tasks.md             # Phase 2 output (/speckit-tasks command)
```

### Source Code (repository root)

```text
drive.sh                                            # Thin ~25-line Docker wrapper (auto up -d + TTY/-T)

config/
└── default.yaml                                    # Add car: section (steer_trim: -21, manual_idle_timeout_s: 0.45)

src/autonomous_rc_car/
├── __init__.py                                     # Export CarConfig, CarCameraSource, RCCarActuator, ManualDriveSession
├── cli.py                                          # Wire --source car, --dry-run, --manual, --no-camera, --stream-url, --check
├── core_pipeline/
│   ├── __init__.py                                 # Export CarConfig
│   └── config.py                                   # Add CarConfig, ALLOWED_SOURCES += "car", car_overrides
└── car_bridge/                                     # Component subpackage (005-car-bridge)
    ├── __init__.py
    ├── protocol.py                                 # 16-byte XOR packet builder & steer/throttle/reverse calibration
    ├── camera.py                                   # CarCameraSource (TCP probe, latest-frame grabber, deadlock-free close)
    ├── actuator.py                                 # RCCarActuator (5x arming, 20 Hz UDP, watchdog, 10x stop, dry-run)
    └── manual.py                                   # ManualDriveSession + run_terminal_manual (POSIX cbreak)

tests/
├── unit/
│   ├── test_config.py                              # Update extras test (use app:) + CarConfig fail-fast tests
│   └── test_car_bridge.py                          # Protocol, actuator, camera probe/close, manual session tests
└── integration/
    └── test_car_loopback.py                        # --source car + --dry-run + --manual + --check loopback tests
```

**Structure Decision**: Organize all physical car hardware, safety, and manual driving logic under `src/autonomous_rc_car/car_bridge/` per Constitution `v1.5.0`, cleanly separating `protocol.py`, `camera.py`, `actuator.py`, and `manual.py`, with a thin bash convenience wrapper in `drive.sh` and zero host Python scripts.

## Complexity Tracking

> No Constitution Check violations; nothing to justify.
