"""Home Assistant integration tests for Kamera-Flow."""

from __future__ import annotations

import json

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.kamera_flow.const import DOMAIN
from tests.conftest import sample_raw_config, setup_kamera_flow


async def test_config_flow_and_entities(hass: HomeAssistant) -> None:
    """Test UI config flow with JSON config and created entities."""
    raw = sample_raw_config()
    payload = {
        "cameras": raw["cameras"],
        "slots": raw["slots"],
        "neighbors": raw["neighbors"],
    }

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    assert result["type"] is FlowResultType.FORM

    result2 = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={
            "name": "Kamera-Flow",
            "sun_entity": "sun.sun",
            "hold_seconds": 15,
            "motion_hold_seconds": 6,
            "min_dwell_seconds": 8,
            "config_json": json.dumps(payload),
        },
    )
    assert result2["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    assert hass.states.get("sensor.kamera_flow_front").state == "front_door"
    assert hass.states.get("sensor.kamera_flow_garden").state == "backyard"
    assert hass.states.get("sensor.kamera_flow_aktiv_rute").state == "Stille"
    assert hass.states.get("sensor.kamera_flow_aktive_kameraer").state == "0"
    assert hass.states.get("switch.kamera_flow_aktiv").state == "on"
    assert hass.states.get("switch.kamera_flow_dagslys_bevaegelse").state == "on"
    assert hass.states.get("switch.kamera_flow_parkeret_bil_filter").state == "on"
    assert float(hass.states.get("number.kamera_flow_hold_tid").state) == 15.0
    assert float(hass.states.get("number.kamera_flow_min_visningstid").state) == 8.0


async def test_live_state_changes_services_and_switches(hass: HomeAssistant) -> None:
    """Test reactive sensor triggers, pin/reset services, and master switch."""
    hass.states.async_set("sun.sun", "above_horizon")
    hass.states.async_set("binary_sensor.driveway_person", "off")
    hass.states.async_set("binary_sensor.carport_person", "off")
    hass.states.async_set("binary_sensor.printer_active", "on")

    await setup_kamera_flow(hass)

    # Secondary fallback active when all quiet and printer_active is on
    front_state = hass.states.get("sensor.kamera_flow_front")
    assert front_state is not None
    assert front_state.state == "printer_cam"
    assert front_state.attributes["state_phase"] == "secondary_fallback"

    # Person detected in driveway -> immediate switch and route update
    hass.states.async_set("binary_sensor.driveway_person", "on")
    await hass.async_block_till_done()

    front_state = hass.states.get("sensor.kamera_flow_front")
    assert front_state.state == "driveway"
    assert front_state.attributes["state_phase"] == "active"
    assert front_state.attributes["priority"] == 75
    assert hass.states.get("sensor.kamera_flow_aktiv_rute").state == "Driveway"
    assert hass.states.get("sensor.kamera_flow_aktive_kameraer").state == "1"

    # Pin slot to carport via service
    await hass.services.async_call(
        DOMAIN,
        "pin_camera",
        {"slot": "front", "camera_key": "carport", "duration_seconds": 60},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get("sensor.kamera_flow_front").state == "carport"
    assert (
        hass.states.get("sensor.kamera_flow_front").attributes["state_phase"]
        == "pinned"
    )

    # Reset slot via service -> returns to active driveway
    await hass.services.async_call(
        DOMAIN,
        "reset_slot",
        {"slot": "front"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get("sensor.kamera_flow_front").state == "driveway"

    # Turn master switch off -> forces primary fallback (front_door)
    await hass.services.async_call(
        "switch",
        "turn_off",
        {"entity_id": "switch.kamera_flow_aktiv"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get("sensor.kamera_flow_front").state == "front_door"
    assert (
        hass.states.get("sensor.kamera_flow_front").attributes["reason"] == "disabled"
    )

    # Turn parked vehicle filter switch off and back on, and check diagnostic attribute
    await hass.services.async_call(
        "switch",
        "turn_off",
        {"entity_id": "switch.kamera_flow_parkeret_bil_filter"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get("switch.kamera_flow_parkeret_bil_filter").state == "off"
    assert (
        hass.states.get("sensor.kamera_flow_aktive_kameraer").attributes[
            "filtered_vehicle_count"
        ]
        == 0
    )
