# Research and Technical Decisions: `006-web-app`

**Updated**: 2026-12-24 | **Spec**: [spec.md](./spec.md)

## 1. Flask and a plain page

- **Decision**: Flask serving static HTML, CSS and JavaScript on `0.0.0.0:8000`.
- **Rationale**: Works offline on the car's Wi-Fi, needs no build step, easy to test.
- **Alternatives considered**: FastAPI with WebSockets; React (more dependencies and tooling).

## 2. MJPEG for pictures

- **Decision**: One stream for the camera view and one for the simulator map, each keeping only the latest picture, at most 640 wide.
- **Rationale**: A plain `<img>` plays it; a slow browser cannot hold up driving.
- **Alternatives considered**: WebRTC; base64 pictures in events.

## 3. Server-sent events for numbers

- **Decision**: `GET /api/events` pushes a snapshot about ten times a second at most, at least once a second, and on every change of mode.
- **Alternatives considered**: Frequent polling.

## 4. Manual input by POST with a watchdog

- **Decision**: The page posts on every press and release, and every 100 ms while held. A 50 ms server loop ticks the `ManualDriveSession` of `005`, which stops the car after `car.manual_idle_timeout_s`.
- **Rationale**: Reuses the car's safety logic.
- **Alternatives considered**: A separate WebSocket server.

## 5. One session, mode lock

- **Decision**: One lock-protected state: `IDLE`, `AUTONOMOUS`, `MANUAL`, `ESTOP`.
- **Rationale**: One owner of the car; no human input during autonomous driving.

## 6. Session settings with explicit save

- **Decision**: Keep changes in memory; **Save to Config** writes the YAML file in one step (temporary file, then replace).
- **Rationale**: Trying a slider must not change the file. Saving rewrites the whole file, so its comments are lost.

## 7. Real time for watched runs

- **Decision**: Simulator and recording runs are paced to the clock; the simulator draws ahead and skips late pictures (see `004-fpv-simulator`).
- **Alternatives considered**: Running as fast or slow as the computer can.
