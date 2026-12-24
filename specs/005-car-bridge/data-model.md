# Data Model: `005-car-bridge`

**Updated**: 2026-12-24 | [spec.md](./spec.md)

## 1. `CarConfig` (`src/autonomous_rc_car/core_pipeline/config.py`)
Validated external hardware, protocol, calibration, and safety configuration under `car:` in `config/default.yaml`:

| Field | Type | Code fallback | `config/default.yaml` | Constraints |
| --- | --- | --- | --- | --- |
| `stream_url` | `str` | `"rtsp://172.16.11.1/live/ch00_1"` | `"rtsp://172.16.11.1/live/ch00_1"` | Non-empty string |
| `host` | `str` | `"172.16.11.1"` | `"172.16.11.1"` | Non-empty string |
| `port` | `int` | `23458` | `23458` | `1 <= port <= 65535` |
| `send_hz` | `float` | `20.0` | `20.0` | `0.0 < send_hz <= 100.0` |
| `watchdog_timeout_s` | `float` | `0.30` | `0.30` | `0.0 < watchdog_timeout_s <= 5.0` |
| `stream_timeout_s` | `float` | `1.50` | `1.50` | `0.0 < stream_timeout_s <= 10.0` |
| `camera_fps` | `float` | `25.0` | `25.0` | `1.0 <= camera_fps <= 120.0`; picture rate of car videos |
| `stop_burst_count` | `int` | `10` | `10` | `1 <= stop_burst_count <= 50` |
| `stop_burst_interval_s` | `float` | `0.05` | `0.05` | `0.0 <= stop_burst_interval_s <= 0.5` |
| `packet_base_hex` | `str` | `"ca 47 d5 00 00 00 00 00 66 80 80 80 00 00 80 99"` | `"ca 47 d5 00 00 00 00 00 66 80 80 80 00 00 80 99"` | Must parse to exactly `16` bytes |
| `steer_invert` | `bool` | `False` | `false` | Boolean (YAML-configured) |
| `steer_trim` | `int` | `0` | `-21` *(for the car now in use; straight byte `107`)* | `-64 <= steer_trim <= 64` |
| `steer_center` | `int` | `128` | `128` | `steer_min_byte <= steer_center <= steer_max_byte` |
| `steer_half_range` | `int` | `64` | `127` | `1 <= steer_half_range <= 127` |
| `steer_min_byte` | `int` | `0` | `0` | `0 <= steer_min_byte <= steer_max_byte <= 255` |
| `steer_max_byte` | `int` | `255` | `255` | `0 <= steer_min_byte <= steer_max_byte <= 255` |
| `throttle_stop` | `int` | `128` | `128` | `0 <= throttle_stop <= throttle_deadband` |
| `throttle_deadband` | `int` | `138` | `138` | `throttle_stop <= throttle_deadband <= throttle_max` |
| `throttle_max` | `int` | `180` | `180` | `throttle_deadband <= throttle_max <= 255` |
| `manual_speed_pct` | `float` | `40.0` | `40.0` | `5.0 <= manual_speed_pct <= 100.0` |
| `manual_idle_timeout_s` | `float` | `0.45` | `0.45` | `0.0 < manual_idle_timeout_s <= 5.0` |

## 2. `ControlPacket` (16-Byte Hardware Frame)
- **Length**: `16` bytes (`bytes`).
- **Base Template**: `ca 47 d5 00 00 00 00 00 66 80 80 80 00 00 80 99`.
- **Dynamic Bytes**:
  - `packet[9]`: steering byte (`0..255`, `steer_center + steer_trim` = straight, i.e., `107` on the car now in use).
  - `packet[10]`: throttle byte (`throttle_stop` (`128`) = stop, `[throttle_deadband..throttle_max]` (`138..180`) = forward, symmetric `[118..76]` = manual-only reverse when `cmd.state == "MANUAL_REVERSE"`).
  - `packet[14]`: XOR checksum = `packet[9] ^ packet[10] ^ packet[11]`.

## 3. State Transitions

### `RCCarActuator` Safety States
- `ARMING` (`__init__` when `dry_run=False`): transmits `5` `NEUTRAL_STOP` packets spaced by `min(0.05, stop_burst_interval_s)` to arm the car's MCU/ESC, then starts the `20 Hz` heartbeat thread. (`dry_run=True` skips socket creation and transmits `0` packets.)
- `IDLE`: neutral stop active (`NEUTRAL_STOP`), heartbeat running if `dry_run=False`.
- `ACTIVE`: receiving `send(cmd)` updates within `watchdog_timeout_s`; sends latest packet at `send_hz`.
- `WATCHDOG_STOP`: triggered automatically if `now - last_send > watchdog_timeout_s` while `speed > 0` → snaps to `NEUTRAL_STOP` + emits `stop_burst_count` stop packets.
- `STOPPED` (`stop()`): snaps to `NEUTRAL_STOP` + synchronously emits `stop_burst_count` stop packets. Final: `send()` is ignored and the heartbeat sends only neutral stops; the only way on is `CLOSED` (FR-016).
- `CLOSED` (`close()`): sends the stop burst, stops heartbeat thread, closes UDP socket.

### `ManualDriveSession` States
- `IDLE` (`Wheel = 50%`, `Speed = 0%`) ↔ `MANUAL` (forward/steering) / `MANUAL_REVERSE` (`S` or `set_command(..., reverse=True)`) → `IDLE` automatically after `manual_idle_timeout_s` (`0.45 s`) without input, or immediately on `set_command(50.0, 0.0)` (browser `keyup`).
- `ESTOP` (on `Space` or `estop()`): snaps immediately to `NEUTRAL_STOP` + `actuator.stop()`; final: keys and commands are ignored, and terminal manual mode ends (FR-016).
