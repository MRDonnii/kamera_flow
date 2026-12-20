"""Number platform for Kamera-Flow."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .const import (
    MAX_DWELL_SECONDS,
    MAX_HOLD_SECONDS,
    MIN_DWELL_SECONDS,
    MIN_HOLD_SECONDS,
)
from .coordinator import KameraFlowCoordinator
from .entity import KameraFlowEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Kamera-Flow number entities."""
    coordinator: KameraFlowCoordinator = entry.runtime_data
    async_add_entities(
        [
            KameraFlowHoldTimeNumber(coordinator),
            KameraFlowMinDwellNumber(coordinator),
        ]
    )


class KameraFlowHoldTimeNumber(KameraFlowEntity, RestoreEntity, NumberEntity):
    """Live-adjustable smart detection cooldown duration in seconds."""

    _attr_icon = "mdi:timer-sand"
    _attr_mode = NumberMode.SLIDER
    _attr_native_min_value = float(MIN_HOLD_SECONDS)
    _attr_native_max_value = float(MAX_HOLD_SECONDS)
    _attr_native_step = 1.0
    _attr_native_unit_of_measurement = UnitOfTime.SECONDS

    def __init__(self, coordinator: KameraFlowCoordinator) -> None:
        super().__init__(coordinator, "hold_tid", "number")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None:
            try:
                val = float(last_state.state)
                if MIN_HOLD_SECONDS <= val <= MAX_HOLD_SECONDS:
                    await self.coordinator.async_set_hold_seconds(val)
            except (TypeError, ValueError):
                pass

    @property
    def native_value(self) -> float:
        return float(self.coordinator.engine.hold_seconds)

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_set_hold_seconds(value)


class KameraFlowMinDwellNumber(KameraFlowEntity, RestoreEntity, NumberEntity):
    """Live-adjustable minimum dwell time before non-urgent camera switches."""

    _attr_icon = "mdi:timer-lock-outline"
    _attr_mode = NumberMode.SLIDER
    _attr_native_min_value = float(MIN_DWELL_SECONDS)
    _attr_native_max_value = float(MAX_DWELL_SECONDS)
    _attr_native_step = 1.0
    _attr_native_unit_of_measurement = UnitOfTime.SECONDS

    def __init__(self, coordinator: KameraFlowCoordinator) -> None:
        super().__init__(coordinator, "min_visningstid", "number")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None:
            try:
                val = float(last_state.state)
                if MIN_DWELL_SECONDS <= val <= MAX_DWELL_SECONDS:
                    await self.coordinator.async_set_min_dwell_seconds(val)
            except (TypeError, ValueError):
                pass

    @property
    def native_value(self) -> float:
        return float(self.coordinator.engine.min_dwell_seconds)

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_set_min_dwell_seconds(value)
