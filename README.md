# Kamera-Flow

[![CI](https://github.com/MRDonnii/kamera_flow/actions/workflows/ci.yml/badge.svg)](https://github.com/MRDonnii/kamera_flow/actions/workflows/ci.yml)

Intelligent Home Assistant camera-director (`kamera_flow`) for 1–6 viewing slots (e.g. Front, Side, Backyard) with smooth movement flow, cooldown holding, priority weighting, and anti-ping-pong logic.

Designed as a drop-in `selector_entity` source for dashboard camera cards such as `ha-home-camera-card`.

## Features

- **Detection Priority Weighting**:
  - `100` (Critical — always interrupts): `doorbell`, `smoke`, `co`, `baby_cry`
  - `85`: `package`, `face`, `license_plate`
  - `75`: `person`
  - `65`: `vehicle`, `car`
  - `45`: `animal`, `pet`
  - `30`: `speaking`, `audio`, `object`
  - `15`: `motion` (only active when `allow_motion` is true, e.g. daylight; can never steal focus from a higher priority)
- **Parked Vehicle Filter (`parked_vehicle_filter`, default `True`)**:
  - When enabled on cameras with a configured `motion` sensor, `vehicle` / `car` detections are ignored unless `motion` is currently `on` or was `on` within `vehicle_motion_grace_seconds` (default `4.0 s`) — including at night (`allow_motion = False`). Other detections (e.g. `person`, `animal`, `doorbell`) are unaffected.
- **Per-Camera State Machine (`idle` → `active` → `cooldown` → `idle`)**:
  - Blinking sensors (`on` → `off` → `on`) resume seamlessly without switching away.
  - Smart detections hold for `hold_seconds` (default `15s`); raw `motion` holds for `motion_hold_seconds` (default `6s`).
- **Anti-Ping-Pong (`min_dwell_seconds`, default `8s`)**:
  - Holds a selected camera for at least `min_dwell_seconds`, unless a critical detection (`>= 95`), a major priority jump (`>= current + 25`), or a neighbor spatial handoff occurs.
- **Spatial Handoff & Active Route (`neighbors`)**:
  - When camera A enters `cooldown` (or was active within `handoff_window_seconds`, default `12s`) and neighbor camera B becomes `active`, Kamera-Flow performs a smooth handoff (`A → B`) and builds an active route (e.g. `Driveway → Carport → Front Door`), resetting after `route_timeout_seconds` (default `45s`) of quiet.
- **Conditional Secondary Fallback**:
  - Each slot supports a primary `fallback_camera` (or dynamic `fallback_select_entity`) plus an optional `secondary_fallback` (e.g. a workshop/printer camera active only when all cameras are quiet).
- **Zero Idle CPU**:
  - Event-driven via `async_track_state_change_event`, with a lightweight 1-second tick only while at least one camera is `active`/`cooldown` or a slot is `pinned`.

## Entities

- `sensor.kamera_flow_<slot_id>` — Selected `camera_key` per slot with rich attributes (`slot_name`, `reason`, `priority`, `active_detection`, `state_phase`, `hold_remaining_s`, `dwell_remaining_s`, `active_cameras`, `last_handoff`, `last_switch`)
- `sensor.kamera_flow_aktiv_rute` — Current movement route (e.g. `Driveway → Carport → Front Door` or `Stille`)
- `sensor.kamera_flow_aktive_kameraer` — Count of cameras currently in `active` or `cooldown`
- `number.kamera_flow_hold_tid` — Live smart cooldown hold time (`3–60 s`)
- `number.kamera_flow_min_visningstid` — Live minimum dwell time (`0–30 s`)
- `switch.kamera_flow_aktiv` — Global auto-switching toggle (forces primary fallback when off)
- `switch.kamera_flow_dagslys_bevaegelse` — Allow raw `motion` during daylight (always blocked below horizon)
- `switch.kamera_flow_parkeret_bil_filter` — Filter out parked `vehicle`/`car` detections without recent camera `motion`

## Services

- `kamera_flow.pin_camera` (`slot`, `camera_key`, `duration_seconds`) — Temporarily pin a slot to a camera.
- `kamera_flow.reset_slot` (`slot`) — Clear an active pin and return to automatic selection.

## Configuration Schema Example

```json
{
  "cameras": {
    "driveway": {
      "name": "Driveway",
      "sensors": {
        "person": ["binary_sensor.driveway_person"],
        "vehicle": ["binary_sensor.driveway_vehicle"],
        "motion": ["binary_sensor.driveway_motion"]
      }
    },
    "carport": {
      "name": "Carport",
      "sensors": {
        "person": ["binary_sensor.carport_person"],
        "motion": ["binary_sensor.carport_motion"]
      }
    },
    "front_door": {
      "name": "Front Door",
      "sensors": {
        "doorbell": ["binary_sensor.front_door_ring"],
        "package": ["binary_sensor.front_door_package"],
        "person": ["binary_sensor.front_door_person"]
      }
    },
    "backyard": {
      "name": "Backyard",
      "sensors": {
        "person": ["binary_sensor.backyard_person"],
        "animal": ["binary_sensor.backyard_animal"]
      }
    },
    "printer_cam": {
      "name": "Workshop Printer",
      "sensors": {}
    }
  },
  "slots": {
    "front": {
      "name": "Front",
      "cameras": ["driveway", "carport", "front_door"],
      "fallback_camera": "front_door",
      "fallback_select_entity": "input_select.front_fallback_camera",
      "secondary_fallback": {
        "camera_key": "printer_cam",
        "condition_entity": "binary_sensor.printer_printing",
        "condition_states": ["on", "printing"],
        "only_when_all_quiet": true
      }
    },
    "garden": {
      "name": "Garden",
      "cameras": ["backyard"],
      "fallback_camera": "backyard"
    }
  },
  "neighbors": {
    "driveway": ["carport"],
    "carport": ["driveway", "front_door"],
    "front_door": ["carport"]
  }
}
```
