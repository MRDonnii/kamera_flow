"""Comprehensive unit tests for the pure-Python KameraFlowEngine."""

from __future__ import annotations

import pytest

from custom_components.kamera_flow.engine import (
    KameraFlowEngine,
    get_detection_priority,
)
from custom_components.kamera_flow.models import ConfigValidationError, parse_config
from tests.conftest import sample_raw_config


def _make_engine(overrides: dict | None = None) -> KameraFlowEngine:
    raw = sample_raw_config()
    if overrides:
        raw.update(overrides)
    return KameraFlowEngine(parse_config(raw))


def test_blinking_sensor_does_not_switch_away() -> None:
    """1. Blinking sensor (on -> off 2s -> on) stays seamlessly on the camera."""
    engine = _make_engine()

    snap = engine.evaluate(0.0, {"binary_sensor.driveway_person": "on"})
    assert snap.slots["front"].selected_camera == "driveway"
    assert snap.slots["front"].state_phase == "active"
    first_switch = snap.slots["front"].last_switch

    # Turns off at t=2.0 -> enters cooldown (15s), stays on driveway
    snap = engine.evaluate(2.0, {"binary_sensor.driveway_person": "off"})
    assert snap.slots["front"].selected_camera == "driveway"
    assert snap.slots["front"].state_phase == "cooldown"
    assert snap.slots["front"].hold_remaining_s == pytest.approx(15.0)

    # Still off 1.5s later -> hold decreases, still on driveway
    snap = engine.evaluate(3.5, {"binary_sensor.driveway_person": "off"})
    assert snap.slots["front"].selected_camera == "driveway"
    assert snap.slots["front"].state_phase == "cooldown"
    assert snap.slots["front"].hold_remaining_s == pytest.approx(13.5)

    # Back on at t=4.0 -> seamlessly active again without switching away
    snap = engine.evaluate(4.0, {"binary_sensor.driveway_person": "on"})
    assert snap.slots["front"].selected_camera == "driveway"
    assert snap.slots["front"].state_phase == "active"
    assert snap.slots["front"].hold_remaining_s == 0.0
    assert snap.slots["front"].last_switch == first_switch


def test_cooldown_holds_then_returns_to_fallback() -> None:
    """2. Cooldown holds camera for hold_seconds (15s), then returns to fallback."""
    engine = _make_engine()

    engine.evaluate(0.0, {"binary_sensor.driveway_person": "on"})
    snap = engine.evaluate(1.0, {"binary_sensor.driveway_person": "off"})
    assert snap.slots["front"].selected_camera == "driveway"
    assert snap.slots["front"].state_phase == "cooldown"
    assert snap.slots["front"].hold_remaining_s == pytest.approx(15.0)

    # Still in cooldown at t=15.0 (14s elapsed < 15s)
    snap = engine.evaluate(15.0, {"binary_sensor.driveway_person": "off"})
    assert snap.slots["front"].selected_camera == "driveway"
    assert snap.slots["front"].state_phase == "cooldown"
    assert snap.slots["front"].hold_remaining_s == pytest.approx(1.0)

    # Expired at t=16.0 -> back to primary fallback (front_door)
    snap = engine.evaluate(16.0, {"binary_sensor.driveway_person": "off"})
    assert snap.slots["front"].selected_camera == "front_door"
    assert snap.slots["front"].state_phase == "fallback"
    assert snap.slots["front"].reason == "fallback"


def test_motion_cooldown_uses_motion_hold_seconds() -> None:
    """Raw motion uses shorter motion_hold_seconds (6s) instead of hold_seconds (15s)."""
    engine = _make_engine()

    engine.evaluate(0.0, {"binary_sensor.driveway_motion": "on"})
    snap = engine.evaluate(1.0, {"binary_sensor.driveway_motion": "off"})
    assert snap.slots["front"].selected_camera == "driveway"
    assert snap.slots["front"].state_phase == "cooldown"
    assert snap.slots["front"].hold_remaining_s == pytest.approx(6.0)

    snap = engine.evaluate(7.0, {"binary_sensor.driveway_motion": "off"})
    assert snap.slots["front"].selected_camera == "front_door"
    assert snap.slots["front"].state_phase == "fallback"


def test_person_beats_motion_and_motion_cannot_steal_from_person() -> None:
    """3. Person (75) beats motion (15) immediately; motion (15) never steals from person (75)."""
    engine = _make_engine()

    # Motion starts on carport
    snap = engine.evaluate(0.0, {"binary_sensor.carport_motion": "on"})
    assert snap.slots["front"].selected_camera == "carport"
    assert snap.slots["front"].priority == 15

    # Person arrives on driveway at t=2 (< min_dwell 8s) -> 75 >= 15 + 25 -> steals focus!
    snap = engine.evaluate(
        2.0,
        {
            "binary_sensor.carport_motion": "on",
            "binary_sensor.driveway_person": "on",
        },
    )
    assert snap.slots["front"].selected_camera == "driveway"
    assert snap.slots["front"].priority == 75

    # Now driveway goes into cooldown while front_door gets raw motion, even after min_dwell
    engine.evaluate(3.0, {"binary_sensor.driveway_person": "off"})
    snap = engine.evaluate(
        12.0,
        {
            "binary_sensor.driveway_person": "off",
            "binary_sensor.front_door_motion": "on",
        },
    )
    assert snap.slots["front"].selected_camera == "driveway"
    assert snap.slots["front"].state_phase == "cooldown"


def test_critical_doorbell_interrupts_within_min_dwell() -> None:
    """4. Critical event (doorbell, 100) interrupts even inside min_dwell_seconds."""
    engine = _make_engine()

    snap = engine.evaluate(0.0, {"binary_sensor.driveway_person": "on"})
    assert snap.slots["front"].selected_camera == "driveway"

    # At t=2s (< min_dwell 8s), doorbell triggers on front_door -> interrupts immediately
    snap = engine.evaluate(
        2.0,
        {
            "binary_sensor.driveway_person": "on",
            "binary_sensor.front_door_ring": "on",
        },
    )
    assert snap.slots["front"].selected_camera == "front_door"
    assert snap.slots["front"].priority == 100
    assert snap.slots["front"].active_detection == "doorbell"


def test_anti_ping_pong_holds_until_min_dwell_expires() -> None:
    """5. Two equal-priority non-neighbor cameras do not switch before min_dwell_seconds."""
    engine = _make_engine()

    # driveway and front_door are NOT direct neighbors in sample config
    snap = engine.evaluate(0.0, {"binary_sensor.driveway_person": "on"})
    assert snap.slots["front"].selected_camera == "driveway"

    # driveway enters cooldown at t=2; front_door gets person at t=3 (< 8s min_dwell)
    engine.evaluate(2.0, {"binary_sensor.driveway_person": "off"})
    snap = engine.evaluate(
        3.0,
        {
            "binary_sensor.driveway_person": "off",
            "binary_sensor.front_door_person": "on",
        },
    )
    assert snap.slots["front"].selected_camera == "driveway"
    assert snap.slots["front"].reason == "min_dwell_hold"
    assert snap.slots["front"].dwell_remaining_s == pytest.approx(5.0)

    # At t=8.0 (min_dwell elapsed) -> switches cleanly to active front_door
    snap = engine.evaluate(
        8.0,
        {
            "binary_sensor.driveway_person": "off",
            "binary_sensor.front_door_person": "on",
        },
    )
    assert snap.slots["front"].selected_camera == "front_door"
    assert snap.slots["front"].state_phase == "active"

    # While both driveway and front_door stay active with equal priority, no ping-pong!
    snap = engine.evaluate(
        20.0,
        {
            "binary_sensor.driveway_person": "on",
            "binary_sensor.front_door_person": "on",
        },
    )
    assert snap.slots["front"].selected_camera == "front_door"


def test_neighbor_handoff_and_active_route() -> None:
    """6. Neighbor handoff switches smoothly within min_dwell and builds active route."""
    engine = _make_engine()

    snap = engine.evaluate(0.0, {"binary_sensor.driveway_person": "on"})
    assert snap.slots["front"].selected_camera == "driveway"
    assert snap.active_route_text == "Driveway"

    # Driveway goes to cooldown and neighbor carport becomes active at t=3 (< min_dwell 8s)
    snap = engine.evaluate(
        3.0,
        {
            "binary_sensor.driveway_person": "off",
            "binary_sensor.carport_person": "on",
        },
    )
    assert snap.slots["front"].selected_camera == "carport"
    assert snap.slots["front"].reason == "handoff"
    assert snap.slots["front"].last_handoff == "Driveway → Carport"
    assert snap.active_route_text == "Driveway → Carport"

    # Carport goes to cooldown and neighbor front_door becomes active at t=5
    snap = engine.evaluate(
        5.0,
        {
            "binary_sensor.carport_person": "off",
            "binary_sensor.front_door_person": "on",
        },
    )
    assert snap.slots["front"].selected_camera == "front_door"
    assert snap.active_route_text == "Driveway → Carport → Front Door"

    # Everything ends at t=6, cooldown expires at t=21, route times out 45s later (t=66)
    engine.evaluate(6.0, {"binary_sensor.front_door_person": "off"})
    snap = engine.evaluate(25.0, {})
    assert snap.active_camera_count == 0
    assert snap.active_route_text == "Driveway → Carport → Front Door"

    snap = engine.evaluate(70.0, {})
    assert snap.active_route_text == "Stille"
    assert snap.active_route_keys == []


def test_daylight_motion_blocked_at_night_or_when_switch_off() -> None:
    """7. Raw motion is ignored when sun is below horizon or daylight switch is off."""
    engine = _make_engine()

    # Sun below horizon -> raw motion ignored, smart detection (person) still works
    engine.sun_above_horizon = False
    snap = engine.evaluate(0.0, {"binary_sensor.driveway_motion": "on"})
    assert snap.slots["front"].selected_camera == "front_door"
    assert snap.slots["front"].state_phase == "fallback"
    assert snap.active_camera_count == 0

    snap = engine.evaluate(
        1.0,
        {
            "binary_sensor.driveway_motion": "on",
            "binary_sensor.driveway_person": "on",
        },
    )
    assert snap.slots["front"].selected_camera == "driveway"
    assert snap.slots["front"].priority == 75

    # Daylight returns, but switch is turned off -> raw motion still ignored
    engine.evaluate(2.0, {"binary_sensor.driveway_person": "off"})
    engine.sun_above_horizon = True
    engine.daylight_motion = False
    snap = engine.evaluate(20.0, {"binary_sensor.driveway_motion": "on"})
    assert snap.slots["front"].selected_camera == "front_door"
    assert snap.slots["front"].state_phase == "fallback"


def test_secondary_fallback_only_when_all_cameras_quiet() -> None:
    """8. Secondary fallback activates only when all cameras are quiet, and yields immediately."""
    engine = _make_engine()

    # Printer active and all cameras quiet -> front shows printer_cam
    snap = engine.evaluate(0.0, {}, {"binary_sensor.printer_active": "on"})
    assert snap.slots["front"].selected_camera == "printer_cam"
    assert snap.slots["front"].state_phase == "secondary_fallback"

    # Activity in garden slot (backyard) -> front is no longer all-quiet, yields to front_door
    snap = engine.evaluate(
        1.0,
        {"binary_sensor.backyard_person": "on"},
        {
            "binary_sensor.backyard_person": "on",
            "binary_sensor.printer_active": "on",
        },
    )
    assert snap.slots["garden"].selected_camera == "backyard"
    assert snap.slots["front"].selected_camera == "front_door"
    assert snap.slots["front"].state_phase == "fallback"

    # Activity in front slot yields immediately to active camera
    snap = engine.evaluate(
        2.0,
        {"binary_sensor.driveway_person": "on"},
        {
            "binary_sensor.driveway_person": "on",
            "binary_sensor.printer_active": "on",
        },
    )
    assert snap.slots["front"].selected_camera == "driveway"
    assert snap.slots["front"].state_phase == "active"


def test_pin_camera_and_reset_slot() -> None:
    """9. pin_camera overrides auto selection until duration expires or reset_slot."""
    engine = _make_engine()

    # Pin front slot to carport for 10s while driveway has a person
    engine.pin_camera("front", "carport", duration_seconds=10.0, now=0.0)
    snap = engine.evaluate(0.0, {"binary_sensor.driveway_person": "on"})
    assert snap.slots["front"].selected_camera == "carport"
    assert snap.slots["front"].state_phase == "pinned"
    assert snap.needs_tick is True

    # At t=10.0 pin expires -> automatically picks active driveway
    snap = engine.evaluate(10.0, {"binary_sensor.driveway_person": "on"})
    assert snap.slots["front"].selected_camera == "driveway"
    assert snap.slots["front"].state_phase == "active"

    # Indefinite pin + manual reset_slot
    engine.pin_camera("front", "backyard", duration_seconds=None, now=11.0)
    snap = engine.evaluate(12.0, {"binary_sensor.driveway_person": "on"})
    assert snap.slots["front"].selected_camera == "backyard"
    assert snap.slots["front"].state_phase == "pinned"

    engine.reset_slot("front")
    snap = engine.evaluate(13.0, {"binary_sensor.driveway_person": "on"})
    assert snap.slots["front"].selected_camera == "driveway"
    assert snap.slots["front"].state_phase == "active"


def test_master_switch_off_forces_all_slots_to_fallback() -> None:
    """10. switch.kamera_flow_aktiv = off forces all slots to fallback."""
    engine = _make_engine()

    engine.enabled = False
    snap = engine.evaluate(
        0.0,
        {
            "binary_sensor.driveway_person": "on",
            "binary_sensor.backyard_person": "on",
        },
        {
            "binary_sensor.driveway_person": "on",
            "binary_sensor.backyard_person": "on",
            "binary_sensor.printer_active": "on",
        },
    )
    assert snap.slots["front"].selected_camera == "front_door"
    assert snap.slots["front"].state_phase == "fallback"
    assert snap.slots["front"].reason == "disabled"
    assert snap.slots["garden"].selected_camera == "backyard"
    assert snap.slots["garden"].state_phase == "fallback"


def test_dynamic_fallback_select_entity() -> None:
    """11. Dynamic fallback_select_entity overrides default fallback when valid."""
    engine = _make_engine()

    snap = engine.evaluate(0.0, {}, {"input_select.front_fallback": "driveway"})
    assert snap.slots["front"].selected_camera == "driveway"
    assert snap.slots["front"].state_phase == "fallback"

    # Invalid/unknown option falls back cleanly to configured fallback_camera
    snap = engine.evaluate(1.0, {}, {"input_select.front_fallback": "unavailable"})
    assert snap.slots["front"].selected_camera == "front_door"


def test_detection_priority_weights_and_major_upgrade() -> None:
    """12. Detection priority table matches specification and >= +25 bypasses min_dwell."""
    assert get_detection_priority("doorbell") == 100
    assert get_detection_priority("smoke") == 100
    assert get_detection_priority("co") == 100
    assert get_detection_priority("baby_cry") == 100
    assert get_detection_priority("package") == 85
    assert get_detection_priority("face") == 85
    assert get_detection_priority("license_plate") == 85
    assert get_detection_priority("person") == 75
    assert get_detection_priority("vehicle") == 65
    assert get_detection_priority("car") == 65
    assert get_detection_priority("animal") == 45
    assert get_detection_priority("pet") == 45
    assert get_detection_priority("speaking") == 30
    assert get_detection_priority("audio") == 30
    assert get_detection_priority("object") == 30
    assert get_detection_priority("motion") == 15

    # Animal (45) vs package (85) -> +40 >= +25 -> switches immediately inside min_dwell
    raw = sample_raw_config()
    raw["cameras"]["driveway"]["sensors"]["animal"] = ["binary_sensor.driveway_animal"]
    engine = KameraFlowEngine(parse_config(raw))

    snap = engine.evaluate(0.0, {"binary_sensor.driveway_animal": "on"})
    assert snap.slots["front"].selected_camera == "driveway"
    assert snap.slots["front"].priority == 45

    snap = engine.evaluate(
        2.0,
        {
            "binary_sensor.driveway_animal": "on",
            "binary_sensor.front_door_package": "on",
        },
    )
    assert snap.slots["front"].selected_camera == "front_door"
    assert snap.slots["front"].priority == 85


def test_needs_tick_false_when_quiet_and_config_validation() -> None:
    """13. needs_tick is False when house is quiet, and invalid camera refs raise error."""
    engine = _make_engine()
    snap = engine.evaluate(0.0, {})
    assert snap.needs_tick is False

    bad = sample_raw_config()
    bad["slots"]["front"]["cameras"].append("missing_cam")
    with pytest.raises(ConfigValidationError):
        parse_config(bad)


def test_parked_vehicle_ignored_when_filter_enabled() -> None:
    """14. Parked vehicle (vehicle=on, motion=off) is ignored and increments filtered_vehicle_count."""
    engine = _make_engine()
    assert engine.parked_vehicle_filter is True

    snap = engine.evaluate(
        0.0,
        {
            "binary_sensor.driveway_vehicle": "on",
            "binary_sensor.driveway_motion": "off",
        },
    )
    assert snap.slots["front"].selected_camera == "front_door"
    assert snap.slots["front"].state_phase == "fallback"
    assert snap.active_camera_count == 0
    assert snap.filtered_vehicle_count == 1
    assert engine.filtered_vehicle_count == 1

    # Other detections (person) still activate normally even while parked vehicle is filtered
    snap = engine.evaluate(
        1.0,
        {
            "binary_sensor.driveway_vehicle": "on",
            "binary_sensor.driveway_motion": "off",
            "binary_sensor.driveway_person": "on",
        },
    )
    assert snap.slots["front"].selected_camera == "driveway"
    assert snap.slots["front"].active_detection == "person"


def test_moving_vehicle_activates_even_at_night() -> None:
    """15. Moving vehicle (vehicle=on + motion=on) activates camera even when allow_motion=False."""
    engine = _make_engine()
    engine.sun_above_horizon = False
    assert engine.allow_motion is False

    snap = engine.evaluate(
        0.0,
        {
            "binary_sensor.driveway_vehicle": "on",
            "binary_sensor.driveway_motion": "on",
        },
    )
    assert snap.slots["front"].selected_camera == "driveway"
    assert snap.slots["front"].state_phase == "active"
    assert snap.slots["front"].active_detection == "vehicle"
    assert snap.slots["front"].priority == 65
    assert snap.filtered_vehicle_count == 0


def test_vehicle_motion_grace_window_allows_short_delay() -> None:
    """16. Motion=on 2s ago followed by motion=off + vehicle=on passes within 4s grace window."""
    engine = _make_engine()
    engine.sun_above_horizon = False  # Works at night too

    # Motion seen at t=0.0
    engine.evaluate(
        0.0,
        {
            "binary_sensor.driveway_motion": "on",
            "binary_sensor.driveway_vehicle": "off",
        },
    )

    # Motion turns off, vehicle turns on at t=2.0 (within 4.0s grace window)
    snap = engine.evaluate(
        2.0,
        {
            "binary_sensor.driveway_motion": "off",
            "binary_sensor.driveway_vehicle": "on",
        },
    )
    assert snap.slots["front"].selected_camera == "driveway"
    assert snap.slots["front"].state_phase == "active"
    assert snap.slots["front"].active_detection == "vehicle"
    assert snap.filtered_vehicle_count == 0


def test_parked_vehicle_activates_when_filter_disabled() -> None:
    """17. When parked_vehicle_filter=False, vehicle=on activates even without motion."""
    engine = _make_engine()
    engine.parked_vehicle_filter = False

    snap = engine.evaluate(
        0.0,
        {
            "binary_sensor.driveway_vehicle": "on",
            "binary_sensor.driveway_motion": "off",
        },
    )
    assert snap.slots["front"].selected_camera == "driveway"
    assert snap.slots["front"].state_phase == "active"
    assert snap.slots["front"].active_detection == "vehicle"
    assert snap.filtered_vehicle_count == 0
