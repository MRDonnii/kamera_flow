"""Shared pytest fixtures and helpers for Kamera-Flow tests."""

from __future__ import annotations

from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.kamera_flow.const import DOMAIN


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable loading custom_components in all tests."""
    yield


def sample_raw_config() -> dict[str, Any]:
    """Return a generic privacy-safe test configuration."""
    return {
        "cameras": {
            "driveway": {
                "name": "Driveway",
                "sensors": {
                    "person": ["binary_sensor.driveway_person"],
                    "vehicle": ["binary_sensor.driveway_vehicle"],
                    "motion": ["binary_sensor.driveway_motion"],
                },
            },
            "carport": {
                "name": "Carport",
                "sensors": {
                    "person": ["binary_sensor.carport_person"],
                    "vehicle": ["binary_sensor.carport_vehicle"],
                    "motion": ["binary_sensor.carport_motion"],
                },
            },
            "front_door": {
                "name": "Front Door",
                "sensors": {
                    "doorbell": ["binary_sensor.front_door_ring"],
                    "package": ["binary_sensor.front_door_package"],
                    "person": ["binary_sensor.front_door_person"],
                    "motion": ["binary_sensor.front_door_motion"],
                },
            },
            "backyard": {
                "name": "Backyard",
                "sensors": {
                    "person": ["binary_sensor.backyard_person"],
                    "animal": ["binary_sensor.backyard_animal"],
                    "motion": ["binary_sensor.backyard_motion"],
                },
            },
            "printer_cam": {
                "name": "Printer",
                "sensors": {},
            },
        },
        "slots": {
            "front": {
                "name": "Front",
                "cameras": ["driveway", "carport", "front_door"],
                "fallback_camera": "front_door",
                "fallback_select_entity": "input_select.front_fallback",
                "secondary_fallback": {
                    "camera_key": "printer_cam",
                    "condition_entity": "binary_sensor.printer_active",
                    "condition_states": ["on", "printing"],
                    "only_when_all_quiet": True,
                },
            },
            "garden": {
                "name": "Garden",
                "cameras": ["backyard"],
                "fallback_camera": "backyard",
            },
        },
        "neighbors": {
            "driveway": ["carport"],
            "carport": ["driveway", "front_door"],
            "front_door": ["carport"],
        },
        "sun_entity": "sun.sun",
        "hold_seconds": 15,
        "motion_hold_seconds": 6,
        "min_dwell_seconds": 8,
        "handoff_window_seconds": 12,
        "route_timeout_seconds": 45,
    }


async def setup_kamera_flow(
    hass: HomeAssistant, options: dict[str, Any] | None = None
) -> MockConfigEntry:
    """Create and set up a Kamera-Flow config entry."""
    merged = sample_raw_config()
    if options:
        merged.update(options)
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Kamera-Flow",
        data={},
        options=merged,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
