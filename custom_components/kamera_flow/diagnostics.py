"""Diagnostics support for Kamera-Flow."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .coordinator import KameraFlowCoordinator


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a Kamera-Flow config entry."""
    coordinator: KameraFlowCoordinator = entry.runtime_data
    snapshot = coordinator.snapshot
    return {
        "entry": {
            "title": entry.title,
            "camera_count": len(coordinator.config.cameras),
            "slot_count": len(coordinator.config.slots),
            "neighbor_edges": {
                k: list(v) for k, v in coordinator.config.neighbors.items()
            },
            "sun_entity": coordinator.config.sun_entity,
            "hold_seconds": coordinator.engine.hold_seconds,
            "motion_hold_seconds": coordinator.config.motion_hold_seconds,
            "min_dwell_seconds": coordinator.engine.min_dwell_seconds,
            "handoff_window_seconds": coordinator.config.handoff_window_seconds,
            "route_timeout_seconds": coordinator.config.route_timeout_seconds,
            "vehicle_motion_grace_seconds": coordinator.config.vehicle_motion_grace_seconds,
        },
        "runtime": {
            "enabled": coordinator.engine.enabled,
            "daylight_motion": coordinator.engine.daylight_motion,
            "parked_vehicle_filter": coordinator.engine.parked_vehicle_filter,
            "filtered_vehicle_count": coordinator.engine.filtered_vehicle_count,
            "sun_above_horizon": coordinator.engine.sun_above_horizon,
            "allow_motion": coordinator.engine.allow_motion,
            "active_route": snapshot.active_route_text if snapshot else None,
            "active_camera_count": snapshot.active_camera_count if snapshot else 0,
            "slots": {
                slot_id: {
                    "selected_camera": dec.selected_camera,
                    "state_phase": dec.state_phase,
                    "reason": dec.reason,
                    "priority": dec.priority,
                    "hold_remaining_s": dec.hold_remaining_s,
                    "dwell_remaining_s": dec.dwell_remaining_s,
                }
                for slot_id, dec in snapshot.slots.items()
            }
            if snapshot
            else {},
        },
    }
