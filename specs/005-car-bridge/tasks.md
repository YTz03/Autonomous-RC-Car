---
description: "Task list for 005-car-bridge (Pure-Docker Real RC Car Wi-Fi Bridge, Safety Layer, Manual Mode & Diagnostics)"
---

# Tasks: Real RC Car Wi-Fi Bridge, Safety Layer & Manual Mode

**Input**: Design documents from `/specs/005-car-bridge/`
**Prerequisites**: `plan.md` (required), `spec.md` (required for user stories), `research.md`, `data-model.md`, `contracts/`
**Execution Environment**: All code, tests, and validation commands MUST run inside the `autonomous-rc-car` Docker container (`docker compose exec app ...` or `./drive.sh ...`).
**Tests**: Test-verified per feature per Constitution Principle VII — unit and loopback integration `pytest` tests are written alongside implementation and verified inside Docker without needing physical hardware connected.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: User story label (`[US1]`–`[US5]`) for User Story phases only
- Every task includes exact file paths and explicit `data-model.md` citations for constrained fields.

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Initialize `car:` configuration defaults and the `car_bridge/` subpackage per Constitution `v1.5.0`.

- [X] T001 Add `car:` configuration section per `contracts/config_and_cli.md` (including calibrated `steer_trim: -21` and `manual_idle_timeout_s: 0.45`) in `config/default.yaml`
- [X] T002 [P] Create `car_bridge` subpackage initializer in `src/autonomous_rc_car/car_bridge/__init__.py`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Validate all `CarConfig` hardware, protocol, calibration, and safety settings upfront before any network connection or run directory is created.

**⚠️ CRITICAL**: No user story implementation begins until this phase is complete.

- [X] T003 Implement `CarConfig` dataclass (`CarConfig.stream_url`, `CarConfig.host`, `CarConfig.port`, `CarConfig.send_hz`, `CarConfig.watchdog_timeout_s`, `CarConfig.stream_timeout_s`, `CarConfig.stop_burst_count`, `CarConfig.stop_burst_interval_s`, `CarConfig.packet_base_hex`, `CarConfig.steer_invert`, `CarConfig.steer_trim`, `CarConfig.steer_center`, `CarConfig.steer_half_range`, `CarConfig.steer_min_byte`, `CarConfig.steer_max_byte`, `CarConfig.throttle_stop`, `CarConfig.throttle_deadband`, `CarConfig.throttle_max`, `CarConfig.manual_speed_pct`, `CarConfig.manual_idle_timeout_s` per `data-model.md`), add `"car"` to `ALLOWED_SOURCES` (defaulting `video_path` when `source in {"sim", "car"}`), attach `PipelineConfig.car`, add `car_overrides` to `load_config()` in `src/autonomous_rc_car/core_pipeline/config.py`, and export `CarConfig` in `src/autonomous_rc_car/core_pipeline/__init__.py`
- [X] T004 [P] Update `test_override_deep_merge_and_extras_preserved` (verify `cfg.car.port` and use `app:` for `cfg.extras`) and add `CarConfig` fail-fast validation unit tests (unknown `car:` keys, invalid port, non-positive `send_hz`/timeouts, malformed `packet_base_hex`, out-of-range byte bounds, `throttle_max < throttle_deadband`) in `tests/unit/test_config.py`

**Checkpoint**: `CarConfig` loads and fails fast upfront on invalid settings; `001`–`004` config tests stay green.

---

## Phase 3: User Story 5 - External Hardware Calibration & Protocol Fidelity (Priority: P2)

**Goal**: Implement the exact 16-byte `naomital/my-car-control` XOR-checksummed control packet encoder and unit steering/throttle calibration mapping.

**Independent Test**: Unit-test `parse_base_packet`, `map_wheel_byte`, `map_throttle_byte`, and `build_control_packet` across neutral, full-left/right, inverted steering, `steer_trim = -21`, strict `Speed = 0% -> throttle_stop`, deadband, max cap, manual reverse, and XOR checksum (`packet[9] ^ packet[10] ^ packet[11]`).

- [X] T005 [US5] Implement `parse_base_packet()`, `map_wheel_byte()`, `map_throttle_byte(reverse=...)`, and `build_control_packet()` (`ControlPacket` 16-byte layout, `MANUAL_REVERSE` mirroring, and XOR checksum per `data-model.md` and `contracts/interfaces.md`) in `src/autonomous_rc_car/car_bridge/protocol.py`
- [X] T006 [P] [US5] Add protocol & calibration unit tests (`steer_trim = -21 -> 107`, exact starter base bytes, steering inversion/trim/clamping, strict zero throttle vs. deadband-to-max scaling, manual reverse, XOR checksum) in `tests/unit/test_car_bridge.py`

**Checkpoint**: 16-byte hardware packets match `naomital/my-car-control` byte-for-byte across all calibration cases.

---

## Phase 4: User Story 2 - Emergency Stop, Watchdog & Dry-Run Safety (Priority: P1)

**Goal**: Implement `RCCarActuator` (`CommandSink`) with 5-packet neutral arming warmup, steady `20 Hz` UDP heartbeat, `0.30 s` watchdog auto-stop, synchronous `10×` neutral-stop burst on `stop()`/`close()`, and complete UDP radio silence under `--dry-run`.

**Independent Test**: Run `RCCarActuator` against a local loopback `AF_INET`/`SOCK_DGRAM` receiver inside Docker and verify 5-packet arming + steady heartbeat rate, watchdog trip + stop burst on stalled commands, `stop_burst_count` packets on `stop()`/`close()`, live `update_calibration(steer_trim=...)`, and `0` packets sent when `dry_run=True`.

- [X] T007 [US2] Implement `RCCarActuator` (`RCCarActuator` transitions `ARMING` -> `IDLE` -> `ACTIVE` -> `WATCHDOG_STOP` / `ESTOP` -> `CLOSED` per `data-model.md` and `contracts/interfaces.md`) with 5-packet neutral arming burst, background UDP heartbeat thread, watchdog timeout, repeated neutral-stop burst, live `update_calibration(steer_trim=...)`, and `dry_run` silence in `src/autonomous_rc_car/car_bridge/actuator.py`
- [X] T008 [P] [US2] Add loopback UDP actuator unit tests verifying 5-packet arming, `20 Hz` heartbeat, watchdog trip & recovery, `stop_burst_count` stop burst on `stop()`/`close()`, live `update_calibration(steer_trim=...)`, and zero packets transmitted under `dry_run=True` in `tests/unit/test_car_bridge.py`

**Checkpoint**: Hardware actuator safety guarantees (arming, watchdog, 10× stop burst, dry-run silence) verified offline.

---

## Phase 5: User Story 4 - Low-Latency Latest-Frame Camera Feed, Diagnostics & Clean Shutdown (Priority: P2)

**Goal**: Implement `CarCameraSource` (`FrameSource`) with fast TCP reachability pre-check (`probe_rtsp_tcp()`, `<= 1.5 s` before FFmpeg), `check_car_connection()` (`--check` TCP + RTSP `DESCRIBE` diagnostic), TCP→UDP transport probing, asynchronous latest-frame capture, `max(5.0, stream_timeout_s)` live RTSP cold-start, `stream_timeout_s` stall timeout, and thread-safe `_grab_loop`-owned `VideoCapture.release()`.

**Independent Test**: Inject mock captures and TCP probes into `CarCameraSource` plus loopback RTSP `DESCRIBE` and real `cv2.VideoCapture` close tests inside Docker to verify newest-frame delivery (`frames_dropped > 0`), `ConnectionRefusedError` Local Network hint vs timeout Wi-Fi hint, `--check` `200 OK` vs failure, `read() -> None` within `stream_timeout_s`, and `< 3.0 s` deadlock-free `close()`.

- [X] T009 [US4] Implement `probe_rtsp_tcp()` (fast `<= 1.5 s` TCP pre-check distinguishing `ConnectionRefusedError` Local Network hint vs timeout car Wi-Fi hint), `check_car_connection()` (TCP + RTSP `DESCRIBE` diagnostic), and `CarCameraSource` (`FrameSource` interface per `contracts/interfaces.md`) with TCP→UDP `OPENCV_FFMPEG_CAPTURE_OPTIONS`, `max(5.0, stream_timeout_s)` live RTSP cold-start, background daemon grabber owning `_release_cap_once()`, latest-frame overwrite slot, `stream_timeout_s` disconnect handling, and injectable `capture_factory` and `tcp_probe` in `src/autonomous_rc_car/car_bridge/camera.py`
- [X] T010 [P] [US4] Add unit tests for `CarCameraSource`, `probe_rtsp_tcp()`, and `check_car_connection()` verifying latest-frame freshness (stale frames dropped), monotonic timestamps, `ConnectionRefusedError` Local Network hint vs timeout Wi-Fi hint, loopback RTSP `DESCRIBE` `200 OK` vs failure, clean `stream_timeout_s` termination, and real `cv2.VideoCapture` deadlock-free `close()` (`< 3.0 s`) in `tests/unit/test_car_bridge.py`

**Checkpoint**: Live camera acquisition stays low-latency, fails fast with exact diagnostics when unreachable/refused, and closes safely without FFmpeg deadlocks.

---

## Phase 6: User Story 3 - Interactive Manual Driving Mode & Shared Web-Ready Control (Priority: P1)

**Goal**: Implement reusable `ManualDriveSession` (pulse/auto-stop at `manual_idle_timeout_s = 0.45 s`, `W`/`S`/`A`/`D`/`C`, `+`/`-` speed cap, `[`/`]` live visual trim, `Space` E-STOP, `Q` quit, directly reusable by `006-web-app` with instant `set_command()` stop on browser `keyup`) and POSIX terminal loop `run_terminal_manual()` with optional RTSP camera recording and `--no-camera` fallback.

**Independent Test**: Drive `ManualDriveSession` with a mock clock and mock actuator verifying `W`/`S`/`A`/`D`/`C` steering/throttle, `+`/`-` cap adjustments, `[`/`]` live trim, automatic neutral stop after `manual_idle_timeout_s` (`0.45 s`), instant `set_command(50, 0)` stop, instant `Space` E-STOP, and `run_terminal_manual()` with `--no-camera`.

- [X] T011 [US3] Implement `ManualDriveSession` (`IDLE`/`MANUAL`/`MANUAL_REVERSE`/`ESTOP` transitions per `data-model.md` and `contracts/interfaces.md`, simultaneous `W`/`S`+`A`/`D`, `C` center, `[`/`]` live visual trim — no `I` key) and `run_terminal_manual()` (POSIX `termios`/`tty.setcbreak` + `select`, optional `CarCameraSource` + `RunRecorder`, clean terminal restore, tuned `steer_trim` YAML printout) in `src/autonomous_rc_car/car_bridge/manual.py`
- [X] T012 [P] [US3] Add unit tests verifying `ManualDriveSession` key handling (`w`/`s`/`a`/`d`/`c`/`+`/`-`/`[`/`]`/` `/`q`), single-key-repeat simultaneous driving+steering, `0.45 s` `manual_idle_timeout_s` auto-neutral, instant `set_command(50, 0)` stop, `estop()`, `set_command(reverse=...)`, live trim clamping, and `close()` stop burst in `tests/unit/test_car_bridge.py`

**Checkpoint**: Reusable manual control session and terminal bench mode verified offline.

---

## Phase 7: User Story 1 - Live Autonomous Driving via Pipeline, CLI & Thin 1-Command Launcher (Priority: P1) 🎯 MVP

**Goal**: Wire `--source car`, `--dry-run`, `--manual`, `--no-camera`, `--stream-url`, and `--check` into `cli.py` and provide thin `./drive.sh` shortcut so unchanged `002` + `003` drives the physical car directly inside Docker with 1:1 recording and `Ctrl+C` stop-burst safety.

**Independent Test**: Run `cli.main(["--source", "car", ...])`, `--dry-run`, `--check`, and `--manual --no-camera` against a mock camera stream + loopback RTSP/UDP receivers inside Docker and verify `>= 30 FPS`, valid UDP packets, 0 packets in `--dry-run`, `--stream-url` override, `--check` pass/fail, and 1:1 `raw.mp4`/`overlay.mp4`/`log.csv`/`meta.json`.

- [X] T013 [US1] Wire `--source {video,sim,car}`, `--dry-run`, `--manual` (defaulting source to `"car"` when `--source` is omitted, rejecting explicit non-`car`), `--no-camera`, `--stream-url`, and `--check` flags (`contracts/config_and_cli.md`), `CarCameraSource` + `RCCarActuator` pipeline integration, `check_car_connection()` dispatch, `run_terminal_manual()` dispatch, and `KeyboardInterrupt` + `finally` `stop()`/`close()` cleanup in `src/autonomous_rc_car/cli.py`
- [X] T014 [P] [US1] Add end-to-end loopback integration tests covering `--source car` autonomous driving (`>= 30 FPS`, UDP packets received, 1:1 `raw.mp4`/`overlay.mp4`/`log.csv`/`meta.json` parity), `--dry-run` (0 UDP packets sent), `--stream-url` override, `--check` against loopback mock RTSP server, and `--manual --no-camera` CLI dispatch in `tests/integration/test_car_loopback.py`
- [X] T015 [P] [US1] Implement thin ~25-line POSIX bash Docker wrapper (`docker compose up -d` auto-start, auto TTY vs `-T`, forwards all args to `python -m autonomous_rc_car "$@"`, zero host Python per `contracts/config_and_cli.md`) in `drive.sh`

**Checkpoint**: Complete `005-car-bridge` autonomous + dry-run + manual + `--check` + thin launcher flows verified end-to-end.

---

## Phase 8: Polish & Docker Verification

**Purpose**: Finalize public exports and verify the full `001`–`005` test suite + CLI/`./drive.sh` smoke checks inside Docker.

- [X] T016 Update `src/autonomous_rc_car/car_bridge/__init__.py` and top-level re-exports (`CarConfig`, `CarCameraSource`, `RCCarActuator`, `ManualDriveSession`, `build_control_packet`, `check_car_connection`, `map_throttle_byte`, `map_wheel_byte`, `parse_base_packet`, `probe_rtsp_tcp`, `run_terminal_manual`) in `src/autonomous_rc_car/__init__.py`
- [X] T017 Run full `pytest -v --cov=autonomous_rc_car` inside `autonomous-rc-car` Docker verifying zero regressions across `001`–`005`
- [X] T018 Run `bash -n drive.sh` and offline `./drive.sh` smoke checks (`--check`, `--source sim --max-duration 1 --no-record`, `--source car --dry-run --stream-url data/videos/4.mp4 --max-duration 0.2 --no-record`) per `specs/005-car-bridge/quickstart.md`

---

## Dependencies & Execution Order

### Phase Dependencies
- **Setup (Phase 1)**: `T001` and `T002` start immediately in parallel.
- **Foundational (Phase 2)**: `T003` depends on `T001`; `T004` runs after/alongside `T003`. **BLOCKS** Phases 3–7.
- **Protocol (Phase 3 / US5)**: `T005` depends on `T003` (`CarConfig`).
- **Actuator (Phase 4 / US2)**: `T007` depends on `T005` (`build_control_packet`).
- **Camera & Diagnostics (Phase 5 / US4)**: `T009` depends on `T003` (`CarConfig`) — can run in parallel with Phases 3–4!
- **Manual Mode (Phase 6 / US3)**: `T011` depends on `T007` (`RCCarActuator`) and `T009` (`CarCameraSource`).
- **Autonomous CLI & Thin Launcher MVP (Phase 7 / US1)**: `T013` depends on `T007`, `T009`, `T011`; `T015` (`drive.sh`) can run in parallel with `T013`.
- **Polish (Phase 8)**: Depends on Phases 3–7.

### Parallel Opportunities
- `T001` and `T002` in Phase 1.
- `T009` (`camera.py`) in parallel with `T005` (`protocol.py`) / `T007` (`actuator.py`) after Phase 2.
- `T015` (`drive.sh`) in parallel with `T013` (`cli.py`).
- `T004`, `T006`, `T008`, `T010`, `T012`, `T014` tests alongside their target modules.

---

## Parallel Example: Foundational & Hardware Modules

```text
T003 [Core] CarConfig in src/autonomous_rc_car/core_pipeline/config.py
  ├── T005 [US5] protocol.py  ──► T007 [US2] actuator.py
  └── T009 [US4] camera.py    ──► T011 [US3] manual.py ──► T013 [US1] cli.py
                                                          └── T015 [US1] drive.sh
```

---

## Implementation Strategy

### Incremental Delivery
1. Complete **Setup + Foundational** (`T001`–`T004`).
2. Build **Protocol (`US5`)** + **Actuator Safety (`US2`)** and **Camera + Diagnostics (`US4`)** in parallel, verifying every byte, arming burst, watchdog trip, stop burst, fast TCP reachability pre-check, `--check`, and deadlock-free close offline.
3. Layer **Manual Mode (`US3`)**, **CLI `--source car`**, and **thin `./drive.sh` (`US1`)** → run full Docker `pytest` + `./drive.sh` smoke checks (`T016`–`T018`).
