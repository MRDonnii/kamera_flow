"""Base entity for Kamera-Flow."""

from __future__ import annotations

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, NAME, VERSION
from .coordinator import KameraFlowCoordinator


class KameraFlowEntity(Entity):
    """Common base class for all Kamera-Flow entities."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self,
        coordinator: KameraFlowCoordinator,
        key: str,
        platform: str,
        *,
        translation_key: str | None = None,
    ) -> None:
        self.coordinator = coordinator
        self._key = key
        entry_id = coordinator.entry.entry_id
        self._attr_unique_id = f"{entry_id}_{key}"
        self._attr_translation_key = translation_key or key
        self.entity_id = f"{platform}.{DOMAIN}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name=coordinator.entry.title or NAME,
            manufacturer="MRDonnii",
            model=NAME,
            sw_version=VERSION,
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_added_to_hass(self) -> None:
        """Subscribe to coordinator updates."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                self.coordinator.signal_name,
                self._handle_coordinator_update,
            )
        )

    @callback
    def _handle_coordinator_update(self) -> None:
        """Write updated entity state to Home Assistant."""
        self.async_write_ha_state()
