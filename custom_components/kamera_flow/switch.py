"""Switch platform for Kamera-Flow."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_OFF
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .coordinator import KameraFlowCoordinator
from .entity import KameraFlowEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Kamera-Flow switch entities."""
    coordinator: KameraFlowCoordinator = entry.runtime_data
    async_add_entities(
        [
            KameraFlowActiveSwitch(coordinator),
            KameraFlowDaylightMotionSwitch(coordinator),
            KameraFlowParkedVehicleFilterSwitch(coordinator),
        ]
    )


class KameraFlowActiveSwitch(KameraFlowEntity, RestoreEntity, SwitchEntity):
    """Master switch enabling or disabling automatic camera switching."""

    _attr_icon = "mdi:auto-fix"

    def __init__(self, coordinator: KameraFlowCoordinator) -> None:
        super().__init__(coordinator, "aktiv", "switch")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None:
            await self.coordinator.async_set_enabled(last_state.state != STATE_OFF)

    @property
    def is_on(self) -> bool:
        return self.coordinator.engine.enabled

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_enabled(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_enabled(False)


class KameraFlowDaylightMotionSwitch(KameraFlowEntity, RestoreEntity, SwitchEntity):
    """Switch allowing raw motion detections during daylight hours."""

    _attr_icon = "mdi:motion-sensor"

    def __init__(self, coordinator: KameraFlowCoordinator) -> None:
        super().__init__(coordinator, "dagslys_bevaegelse", "switch")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None:
            await self.coordinator.async_set_daylight_motion(last_state.state != STATE_OFF)

    @property
    def is_on(self) -> bool:
        return self.coordinator.engine.daylight_motion

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "sun_entity": self.coordinator.config.sun_entity,
            "sun_above_horizon": self.coordinator.engine.sun_above_horizon,
            "motion_currently_allowed": self.coordinator.engine.allow_motion,
        }

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_daylight_motion(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_daylight_motion(False)


class KameraFlowParkedVehicleFilterSwitch(KameraFlowEntity, RestoreEntity, SwitchEntity):
    """Switch enabling or disabling the parked-vehicle motion filter."""

    _attr_icon = "mdi:car-off"

    def __init__(self, coordinator: KameraFlowCoordinator) -> None:
        super().__init__(coordinator, "parkeret_bil_filter", "switch")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None:
            await self.coordinator.async_set_parked_vehicle_filter(
                last_state.state != STATE_OFF
            )

    @property
    def is_on(self) -> bool:
        return self.coordinator.engine.parked_vehicle_filter

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "filtered_vehicle_count": self.coordinator.engine.filtered_vehicle_count,
            "vehicle_motion_grace_seconds": self.coordinator.config.vehicle_motion_grace_seconds,
        }

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_parked_vehicle_filter(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_parked_vehicle_filter(False)
