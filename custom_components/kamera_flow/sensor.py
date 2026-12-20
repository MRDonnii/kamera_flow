"""Sensor platform for Kamera-Flow."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import IDLE_ROUTE_LABEL
from .coordinator import KameraFlowCoordinator
from .entity import KameraFlowEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Kamera-Flow sensor entities."""
    coordinator: KameraFlowCoordinator = entry.runtime_data
    entities: list[SensorEntity] = [
        KameraFlowSlotSensor(coordinator, slot_id)
        for slot_id in coordinator.config.slots
    ]
    entities.extend(
        [
            KameraFlowActiveRouteSensor(coordinator),
            KameraFlowActiveCamerasSensor(coordinator),
        ]
    )
    async_add_entities(entities)


class KameraFlowSlotSensor(KameraFlowEntity, SensorEntity):
    """Sensor exposing the selected camera key for a viewing slot."""

    _attr_icon = "mdi:cctv"

    def __init__(self, coordinator: KameraFlowCoordinator, slot_id: str) -> None:
        self._slot_id = slot_id
        self._slot_name = coordinator.config.slots[slot_id].name
        super().__init__(
            coordinator,
            slot_id,
            "sensor",
            translation_key="slot_camera",
        )
        self._attr_name = self._slot_name

    @property
    def native_value(self) -> str | None:
        decision = self.coordinator.get_slot_decision(self._slot_id)
        if decision is None:
            return self.coordinator.config.slots[self._slot_id].fallback_camera
        return decision.selected_camera

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        decision = self.coordinator.get_slot_decision(self._slot_id)
        if decision is None:
            return {"slot_name": self._slot_name}
        return {
            "slot_name": decision.slot_name,
            "reason": decision.reason,
            "priority": decision.priority,
            "active_detection": decision.active_detection,
            "state_phase": decision.state_phase,
            "hold_remaining_s": decision.hold_remaining_s,
            "dwell_remaining_s": decision.dwell_remaining_s,
            "active_cameras": decision.active_cameras,
            "last_handoff": decision.last_handoff,
            "last_switch": decision.last_switch,
        }


class KameraFlowActiveRouteSensor(KameraFlowEntity, SensorEntity):
    """Sensor exposing the current spatial movement route across cameras."""

    _attr_icon = "mdi:map-marker-path"

    def __init__(self, coordinator: KameraFlowCoordinator) -> None:
        super().__init__(coordinator, "aktiv_rute", "sensor")

    @property
    def native_value(self) -> str:
        snapshot = self.coordinator.snapshot
        if snapshot is None:
            return IDLE_ROUTE_LABEL
        return snapshot.active_route_text

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        snapshot = self.coordinator.snapshot
        if snapshot is None:
            return {
                "route_cameras": [],
                "route_names": [],
                "last_handoff": None,
                "step_count": 0,
            }
        return {
            "route_cameras": snapshot.active_route_keys,
            "route_names": snapshot.active_route_names,
            "last_handoff": snapshot.last_handoff,
            "step_count": len(snapshot.active_route_keys),
        }


class KameraFlowActiveCamerasSensor(KameraFlowEntity, SensorEntity):
    """Sensor counting cameras currently in active or cooldown phase."""

    _attr_icon = "mdi:video-wireless"

    def __init__(self, coordinator: KameraFlowCoordinator) -> None:
        super().__init__(coordinator, "aktive_kameraer", "sensor")

    @property
    def native_value(self) -> int:
        snapshot = self.coordinator.snapshot
        if snapshot is None:
            return 0
        return snapshot.active_camera_count

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        snapshot = self.coordinator.snapshot
        if snapshot is None:
            return {
                "active": [],
                "cooldown": [],
                "details": {},
                "filtered_vehicle_count": 0,
            }
        active: list[str] = []
        cooldown: list[str] = []
        details: dict[str, dict[str, Any]] = {}
        for cam_key, cam in snapshot.cameras.items():
            if cam.phase == "active":
                active.append(cam_key)
            elif cam.phase == "cooldown":
                cooldown.append(cam_key)
            else:
                continue
            details[cam_key] = {
                "name": cam.name,
                "phase": cam.phase,
                "priority": cam.priority,
                "active_detection": cam.active_detection,
                "active_detections": cam.active_detections,
            }
        return {
            "active": active,
            "cooldown": cooldown,
            "details": details,
            "filtered_vehicle_count": snapshot.filtered_vehicle_count,
        }
