---
description: "Task list for 006-web-app (Smartphone & Desktop Autonomous Control Web Application)"
---

# Tasks: Smartphone & Desktop Autonomous Control Web Application

**Input**: Design documents from `/specs/006-web-app/`
**Prerequisites**: `plan.md` (required), `spec.md` (required for user stories), `research.md`, `data-model.md`, `contracts/`
**Execution Environment**: All code, tests, and validation commands MUST run inside the `autonomous-rc-car` Docker container (`docker compose exec app ...` or `./drive.sh ...`).
**Tests**: Test-verified per feature per Constitution Principle VII — unit and Flask `test_client()` API integration tests are written alongside implementation and verified inside Docker without needing physical hardware connected.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: User story label (`[US1]`–`[US5]`) for User Story phases only
- Every task includes exact file paths and explicit `data-model.md` citations for constrained fields.

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Initialize the `web_app/` subpackage per Constitution `v1.5.0` and add optional non-breaking live-streaming hooks to `Pipeline`.

- [X] T001 Create `web_app` subpackage initializer and `static/` directory layout per `plan.md` in `src/autonomous_rc_car/web_app/__init__.py`
- [X] T002 [P] Add backwards-compatible optional `frame_callback` and `realtime_fps` pacing parameters to `Pipeline.__init__()` / `Pipeline.run()` per `contracts/interfaces.md` in `src/autonomous_rc_car/core_pipeline/pipeline.py`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Build thread-safe MJPEG frame broadcasting, session-only validated config management with explicit atomic YAML save, and path-safe recorded runs browsing before wiring the session controller and HTTP routes.

**⚠️ CRITICAL**: No user story implementation begins until this phase is complete.

- [X] T003 Implement `FrameBroadcaster` (`publish_bgr()`, `publish_jpeg()`, `latest()`, `wait_next()`, `mjpeg_stream()` with idle placeholder fallback per `contracts/interfaces.md`) in `src/autonomous_rc_car/web_app/broadcaster.py`
- [X] T004 [P] Implement `ConfigStore` (`load_effective()`, `get_tunable_dict()`, `update_session()`, atomic `save_to_yaml()`, `reset_session()` validating `ConfigUpdateRequest` fields `control.max_speed`, `control.min_speed`, `control.k_offset`, `control.k_heading`, `control.steer_smoothing`, `perception.debug_overlay`, `run.record`, `car.steer_trim`, `car.manual_speed_pct` per `data-model.md` and `contracts/interfaces.md`) in `src/autonomous_rc_car/web_app/config_store.py`
- [X] T005 [P] Implement `RunsStore` (`ALLOWED_RUN_FILES`, `list_runs()` newest-first, path-traversal-guarded `resolve_artifact()` populating `RecordedRunSummary.run_id`, `RecordedRunSummary.source`, `RecordedRunSummary.created_at`, `RecordedRunSummary.frames`, `RecordedRunSummary.duration_s`, `RecordedRunSummary.mean_fps`, `RecordedRunSummary.laps_completed`, `RecordedRunSummary.lane_exits`, `RecordedRunSummary.files` per `data-model.md` and `contracts/interfaces.md`) in `src/autonomous_rc_car/web_app/runs_store.py`
- [X] T006 [P] Add unit tests for `FrameBroadcaster`, `ConfigStore` (session-only vs. explicit atomic `save_to_yaml()`/`reset_session()` and invalid bounds rejection), and `RunsStore` (newest-first listing, metadata extraction, path-traversal rejection) in `tests/unit/test_web_app.py`

**Checkpoint**: Broadcaster, validated config store, and safe runs store verified offline inside Docker.

---

## Phase 3: User Story 1 & 2 Core Backend - Session Manager, Autonomous Runner, Manual Mode & E-STOP (Priority: P1) 🎯 MVP

**Goal**: Implement `SessionManager` managing the single active session (`IDLE` / `AUTONOMOUS` / `MANUAL` / `ESTOP`), locked mode switching while active, strict zero-human-in-the-loop isolation during autonomous runs, `< 0.2 s` Big Red E-STOP, and `005` `ManualDriveSession` integration with `<= 0.45 s` disconnect watchdog.

**Independent Test**: Run `SessionManager` offline inside Docker with `sim`, `video`, and mock `car` actuator/camera factories verifying autonomous telemetry + `FrameBroadcaster` publishing, `SessionConflictError` on locked mode switch and manual-during-autonomous inputs, `< 0.2 s` `estop()`, smooth `send_manual_input()` press/release + `MANUAL_REVERSE` + `set_manual_trim()`, and `<= 0.5 s` disconnect auto-stop.

- [X] T007 [US1] Implement `SessionManager` and `SessionConflictError` managing `WebSessionState` (`WebSessionState.mode`, `WebSessionState.source`, `WebSessionState.dry_run`, `WebSessionState.camera_active`, `WebSessionState.error`, `WebSessionState.run_dir`), `RunLaunchRequest` (`RunLaunchRequest.source`, `RunLaunchRequest.video_path`, `RunLaunchRequest.track`, `RunLaunchRequest.dry_run`, `RunLaunchRequest.record`, `RunLaunchRequest.debug_overlay`, `RunLaunchRequest.realtime`, `RunLaunchRequest.max_duration_s`), `TelemetrySnapshot` (`TelemetrySnapshot.mode`, `TelemetrySnapshot.source`, `TelemetrySnapshot.frames`, `TelemetrySnapshot.fps`, `TelemetrySnapshot.wheel`, `TelemetrySnapshot.speed`, `TelemetrySnapshot.command_state`, `TelemetrySnapshot.confidence`, `TelemetrySnapshot.elapsed_s`, `TelemetrySnapshot.laps_completed`, `TelemetrySnapshot.lane_exits`, `TelemetrySnapshot.steer_trim`, `TelemetrySnapshot.manual_speed_cap`, `TelemetrySnapshot.camera_active`, `TelemetrySnapshot.dry_run`, `TelemetrySnapshot.run_dir`, `TelemetrySnapshot.error`), `ManualInputEvent` (`ManualInputEvent.wheel`, `ManualInputEvent.speed`, `ManualInputEvent.reverse`) per `data-model.md` and `contracts/interfaces.md` — including `start_autonomous()`, `start_manual()`, `send_manual_input()`, `set_manual_trim()`, `set_manual_speed_cap()`, `50 ms` watchdog tick thread (`<= 0.45 s` auto-stop), locked mode switching, `check_car()`, `stop()`, `< 0.2 s` `estop()`, and `close()` in `src/autonomous_rc_car/web_app/session.py`
- [X] T008 [P] [US2] Add unit tests for `SessionManager` verifying autonomous `sim`/`video` run lifecycle + `TelemetrySnapshot` updates, `< 0.2 s` `estop()`, locked mode switch (`SessionConflictError`), manual input rejection during `AUTONOMOUS`, `send_manual_input()` press/release + `MANUAL_REVERSE` + `set_manual_trim()`, and `<= 0.5 s` disconnect auto-stop in `tests/unit/test_web_app.py`

**Checkpoint**: Backend session lifecycle, E-STOP, mode isolation, and manual watchdog verified offline.

---

## Phase 4: User Story 1, 2, 3, 4 - Flask HTTP, SSE & MJPEG Server (Priority: P1/P2)

**Goal**: Expose all REST, SSE telemetry, MJPEG video, config save/reset, and safe runs download endpoints via Flask `create_app()` and `run_web_server()`.

**Independent Test**: Exercise every route via Flask `app.test_client()` inside Docker verifying `200`/`400`/`404`/`409`/`502` responses, MJPEG chunk streaming, `E-STOP`, mode-lock `409`, manual inputs, config save/reset, and path-traversal protection.

- [X] T009 [US1] Implement `create_app()` and `run_web_server()` exposing `GET /`, `/api/state`, `/api/events`, `/api/video.mjpg`, `/api/options`, `POST /api/car/check`, `/api/autonomous/start`, `/api/manual/start`, `/api/manual/input`, `/api/manual/trim`, `/api/manual/speed-cap`, `/api/stop`, `/api/estop`, `/api/config`, `/api/config/save`, `/api/config/reset`, `GET /api/runs`, and `/api/runs/<run_id>/<filename>` plus clean `atexit`/signal shutdown per `contracts/api_and_cli.md` and `contracts/interfaces.md` in `src/autonomous_rc_car/web_app/server.py`
- [X] T010 [P] [US3] Add Flask `test_client()` API integration tests covering `/api/state`, `/api/options`, `/api/car/check`, `/api/autonomous/start`, `/api/video.mjpg`, `/api/estop`, `409` mode-lock & manual-during-autonomous rejection, `/api/manual/*` press/release/trim/speed-cap, `/api/config` + `/api/config/save` + `/api/config/reset` (`400` invalid, `409` during autonomous), and `/api/runs` + safe downloads (`400`/`404` on traversal) in `tests/integration/test_web_api.py`

**Checkpoint**: Complete HTTP/SSE/MJPEG API verified end-to-end via Flask `test_client()`.

---

## Phase 5: User Story 1, 2, 3, 4 - Mobile & Desktop Responsive UI (Priority: P1/P2)

**Goal**: Build the zero-build, offline-capable single-page web UI with always-visible Big Red E-STOP, live overlay feed + telemetry, Autonomous controls, Manual Mode (laptop `keydown`/`keyup` + smartphone split two-thumb **Left/Right** & **Forward/Reverse** pads + live trim), session-only Tuning + **Save to Config**, and Runs browser.

**Independent Test**: Verify `GET /` serves `index.html`, `style.css`, and `app.js` cleanly with zero external CDN URLs, split two-thumb multi-touch handlers, independent `keydown`/`keyup` handlers, mode-lock UI state, and Runs download links.

- [X] T011 [US1] Create responsive single-page HTML layout (status badge + always-visible **Big Red E-STOP**, live MJPEG overlay feed + telemetry bar, Autonomous tab with source/video/track/dry-run/check/Start/Stop, Manual tab with split two-thumb **Left/Right** + **Forward/Reverse** pads + trim & speed-cap sliders + **Save to Config**, Tuning tab with session-only sliders + **Save to Config** / **Reset**, and Runs tab) in `src/autonomous_rc_car/web_app/static/index.html`
- [X] T012 [P] [US2] Create mobile-first dark-mode responsive CSS (`touch-action: none; user-select: none; -webkit-user-select: none` on touch pads and Big Red E-STOP, portrait/landscape layout, locked-tab visual styling) in `src/autonomous_rc_car/web_app/static/style.css`
- [X] T013 [P] [US2] Create vanilla ES2020 frontend controller (`EventSource` `/api/events` telemetry + `/api/state` bootstrap, mode-lock UI disabling mode switch while active, `keydown`/`keyup` `W`/`S`/`A`/`D`/`Space` + multi-touch Pointer Events on split two-thumb pads with `100 ms` hold keepalive + immediate release/`blur`/`visibilitychange` stop, live trim + Save/Reset config, and Runs list/download renderer) in `src/autonomous_rc_car/web_app/static/app.js`

**Checkpoint**: Responsive mobile and desktop UI complete and served locally with zero external CDN dependencies.

---

## Phase 6: User Story 5 - Single-Command CLI Launch & Exports (Priority: P3)

**Goal**: Wire `--web`, `--host`, and `--port` into `cli.py` and finalize package exports so `./drive.sh --web` starts the web app cleanly in one command.

**Independent Test**: Verify `cli.build_parser()` parses `--web`, `--host`, and `--port` with defaults `0.0.0.0:8000`, and `create_app` / `SessionManager` import cleanly from `autonomous_rc_car`.

- [X] T014 [US5] Wire `--web`, `--host` (default `"0.0.0.0"`), and `--port` (default `8000`) flags per `contracts/api_and_cli.md` into `src/autonomous_rc_car/cli.py`
- [X] T015 [P] [US5] Export `create_app`, `SessionManager`, `FrameBroadcaster`, `ConfigStore`, `RunsStore`, and `run_web_server` in `src/autonomous_rc_car/web_app/__init__.py` and export `create_app`, `SessionManager` in `src/autonomous_rc_car/__init__.py`

---

## Phase 7: Polish & Docker Verification

**Purpose**: Verify the full `001`–`006` + `training` test suite and live HTTP server smoke checks inside Docker.

- [X] T016 Run full `pytest -v --cov=autonomous_rc_car` inside `autonomous-rc-car` Docker verifying zero regressions across `001`–`006` + `training`
- [X] T017 Run live HTTP smoke verification of `create_app()` / `--web` startup inside Docker (`GET /`, `/api/state`, `/api/options`, `/api/runs`, `./drive.sh --help`) per `specs/006-web-app/quickstart.md`

---

## Dependencies & Execution Order

### Phase Dependencies
- **Setup (Phase 1)**: `T001` and `T002` start immediately in parallel.
- **Foundational (Phase 2)**: `T003`, `T004`, `T005` depend on `T001` and run in parallel; `T006` tests `T003`–`T005`. **BLOCKS** Phases 3–4.
- **Core Backend (Phase 3 / US1–US2)**: `T007` depends on `T002`–`T005`; `T008` tests `T007`.
- **Flask Server (Phase 4 / US1–US4)**: `T009` depends on `T007`; `T010` tests `T009`.
- **Frontend UI (Phase 5 / US1–US4)**: `T011`–`T013` can run alongside Phase 4 once `contracts/api_and_cli.md` is fixed.
- **CLI & Exports (Phase 6 / US5)**: `T014`–`T015` depend on `T009`.
- **Polish (Phase 7)**: Depends on Phases 1–6.

### Parallel Opportunities
- `T001` and `T002` in Phase 1.
- `T003`, `T004`, and `T005` in Phase 2.
- `T011`, `T012`, and `T013` in Phase 5 (and in parallel with Phase 4).
- `T014` and `T015` in Phase 6.

---

## Parallel Example: Foundational & Frontend

```text
T001 [Setup] web_app/__init__.py   ||  T002 [Setup] core_pipeline/pipeline.py (frame_callback + realtime_fps)
  ├── T003 broadcaster.py  ||  T004 config_store.py  ||  T005 runs_store.py
  └── T007 session.py ──► T009 server.py ──► T014 cli.py
                             └── T011 index.html  ||  T012 style.css  ||  T013 app.js
```

---

## Implementation Strategy

### Incremental Delivery
1. Complete **Setup + Foundational** (`T001`–`T006`).
2. Build **SessionManager (`T007`–`T008`)** + **Flask Server (`T009`–`T010`)** verifying autonomous, manual, E-STOP, mode lock, config save/reset, and runs download offline.
3. Layer **Mobile/Desktop UI (`T011`–`T013`)** + **CLI `--web` (`T014`–`T015`)** → run full Docker `pytest` + live HTTP smoke checks (`T016`–`T017`).

---

## Phase 8: Convergence

- [X] T018 Push current Tuning sliders (`control.max_speed`, `control.min_speed`, `control.k_offset`, `control.k_heading`, `control.steer_smoothing`) plus `perception.debug_overlay` and `run.record` via `POST /api/config` on Apply and before `POST /api/config/save`, and guard `sliderTrim`/`sliderCap` against SSE overwrite while actively dragged in `src/autonomous_rc_car/web_app/static/index.html` and `src/autonomous_rc_car/web_app/static/app.js` per FR-009 / US3/AC1 (partial)
- [X] T019 Close already-opened `source`/`sink` on startup exception in `SessionManager.start_autonomous()` and track/join the manual camera thread (`web-manual-cam`) on `stop()`/`estop()` in `src/autonomous_rc_car/web_app/session.py` with regression tests in `tests/unit/test_web_app.py` per FR-012 / US1/AC2 (partial)
- [X] T020 Expose thread-safe `update_config()`, `save_config()`, and `reset_config()` methods on `SessionManager` (replacing direct `mgr._lock` access in `src/autonomous_rc_car/web_app/server.py`, syncing live `ManualDriveSession` trim/speed-cap if in `MANUAL`, and emitting an SSE snapshot on config reset) with API tests in `tests/integration/test_web_api.py` per FR-009 / contracts/api_and_cli.md (partial)
- [X] T021 Display `created_at` timestamp and render run metadata using safe DOM `textContent` (instead of `innerHTML`) in `loadRuns()` in `src/autonomous_rc_car/web_app/static/app.js` per US4/AC1 (partial)
