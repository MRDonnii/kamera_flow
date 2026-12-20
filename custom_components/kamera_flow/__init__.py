"""The Kamera-Flow integration."""

from __future__ import annotations

import logging

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv

from .const import (
    ATTR_CAMERA_KEY,
    ATTR_DURATION_SECONDS,
    ATTR_SLOT,
    DEFAULT_PIN_DURATION_SECONDS,
    DOMAIN,
    SERVICE_PIN_CAMERA,
    SERVICE_RESET_SLOT,
)
from .coordinator import KameraFlowCoordinator

_LOGGER = logging.getLogger(__name__)

HA_PLATFORMS: list[Platform] = [Platform.SENSOR, Platform.NUMBER, Platform.SWITCH]

PIN_CAMERA_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_SLOT): cv.string,
        vol.Required(ATTR_CAMERA_KEY): cv.string,
        vol.Optional(
            ATTR_DURATION_SECONDS, default=DEFAULT_PIN_DURATION_SECONDS
        ): vol.All(vol.Coerce(float), vol.Range(min=0.0, max=86400.0)),
    }
)

RESET_SLOT_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_SLOT): cv.string,
    }
)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Kamera-Flow from a config entry."""
    coordinator = KameraFlowCoordinator(hass, entry)
    entry.runtime_data = coordinator
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    await coordinator.async_start()
    await hass.config_entries.async_forward_entry_setups(entry, HA_PLATFORMS)

    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    _async_register_services(hass)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, HA_PLATFORMS)
    coordinator: KameraFlowCoordinator | None = hass.data.get(DOMAIN, {}).pop(
        entry.entry_id, None
    )
    if coordinator is not None:
        await coordinator.async_stop()

    if not hass.data.get(DOMAIN):
        hass.data.pop(DOMAIN, None)
        for svc in (SERVICE_PIN_CAMERA, SERVICE_RESET_SLOT):
            if hass.services.has_service(DOMAIN, svc):
                hass.services.async_remove(DOMAIN, svc)

    return unload_ok


async def _async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload config entry when options are updated."""
    await hass.config_entries.async_reload(entry.entry_id)


def _get_coordinators(hass: HomeAssistant) -> list[KameraFlowCoordinator]:
    return list(hass.data.get(DOMAIN, {}).values())


def _async_register_services(hass: HomeAssistant) -> None:
    if hass.services.has_service(DOMAIN, SERVICE_PIN_CAMERA):
        return

    async def handle_pin_camera(call: ServiceCall) -> None:
        coordinators = _get_coordinators(hass)
        if not coordinators:
            raise HomeAssistantError(f"{DOMAIN} er ikke indlæst")
        slot_ref: str = call.data[ATTR_SLOT]
        camera_ref: str = call.data[ATTR_CAMERA_KEY]
        duration: float | None = call.data.get(ATTR_DURATION_SECONDS)
        if duration is not None and duration <= 0:
            duration = None

        for coordinator in coordinators:
            if coordinator.resolve_slot_id(slot_ref) is not None:
                try:
                    await coordinator.async_pin_camera(
                        slot_ref, camera_ref, duration_seconds=duration
                    )
                except ValueError as err:
                    raise HomeAssistantError(str(err)) from err
                return
        raise HomeAssistantError(f"Ukendt slot '{slot_ref}' i {DOMAIN}")

    async def handle_reset_slot(call: ServiceCall) -> None:
        coordinators = _get_coordinators(hass)
        if not coordinators:
            raise HomeAssistantError(f"{DOMAIN} er ikke indlæst")
        slot_ref: str = call.data[ATTR_SLOT]
        for coordinator in coordinators:
            if coordinator.resolve_slot_id(slot_ref) is not None:
                try:
                    await coordinator.async_reset_slot(slot_ref)
                except ValueError as err:
                    raise HomeAssistantError(str(err)) from err
                return
        raise HomeAssistantError(f"Ukendt slot '{slot_ref}' i {DOMAIN}")

    hass.services.async_register(
        DOMAIN,
        SERVICE_PIN_CAMERA,
        handle_pin_camera,
        schema=PIN_CAMERA_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_RESET_SLOT,
        handle_reset_slot,
        schema=RESET_SLOT_SCHEMA,
    )
