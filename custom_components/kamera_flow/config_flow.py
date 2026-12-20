"""Config flow and options flow for Kamera-Flow."""

from __future__ import annotations

import json
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.util import slugify

from .const import (
    CONF_CAMERAS,
    CONF_CONFIG_JSON,
    CONF_HANDOFF_WINDOW_SECONDS,
    CONF_HOLD_SECONDS,
    CONF_MIN_DWELL_SECONDS,
    CONF_MOTION_HOLD_SECONDS,
    CONF_NEIGHBORS,
    CONF_ROUTE_TIMEOUT_SECONDS,
    CONF_SLOTS,
    CONF_SUN_ENTITY,
    DEFAULT_HANDOFF_WINDOW_SECONDS,
    DEFAULT_HOLD_SECONDS,
    DEFAULT_MIN_DWELL_SECONDS,
    DEFAULT_MOTION_HOLD_SECONDS,
    DEFAULT_NAME,
    DEFAULT_ROUTE_TIMEOUT_SECONDS,
    DEFAULT_SUN_ENTITY,
    DOMAIN,
    MAX_DWELL_SECONDS,
    MAX_HOLD_SECONDS,
    MIN_DWELL_SECONDS,
    MIN_HOLD_SECONDS,
)
from .models import ConfigValidationError, parse_config


def _default_options() -> dict[str, Any]:
    return {
        CONF_CAMERAS: {},
        CONF_SLOTS: {},
        CONF_NEIGHBORS: {},
        CONF_SUN_ENTITY: DEFAULT_SUN_ENTITY,
        CONF_HOLD_SECONDS: DEFAULT_HOLD_SECONDS,
        CONF_MOTION_HOLD_SECONDS: DEFAULT_MOTION_HOLD_SECONDS,
        CONF_MIN_DWELL_SECONDS: DEFAULT_MIN_DWELL_SECONDS,
        CONF_HANDOFF_WINDOW_SECONDS: DEFAULT_HANDOFF_WINDOW_SECONDS,
        CONF_ROUTE_TIMEOUT_SECONDS: DEFAULT_ROUTE_TIMEOUT_SECONDS,
    }


def _extract_structured_config(
    user_input: dict[str, Any], base: dict[str, Any]
) -> dict[str, Any]:
    """Build merged options dict from UI or API input and validate via parse_config."""
    merged = dict(base)
    for key in (
        CONF_SUN_ENTITY,
        CONF_HOLD_SECONDS,
        CONF_MOTION_HOLD_SECONDS,
        CONF_MIN_DWELL_SECONDS,
        CONF_HANDOFF_WINDOW_SECONDS,
        CONF_ROUTE_TIMEOUT_SECONDS,
    ):
        if key in user_input and user_input[key] is not None:
            merged[key] = user_input[key]

    if CONF_HOLD_SECONDS in merged:
        merged[CONF_HOLD_SECONDS] = int(merged[CONF_HOLD_SECONDS])
    if CONF_MOTION_HOLD_SECONDS in merged:
        merged[CONF_MOTION_HOLD_SECONDS] = int(merged[CONF_MOTION_HOLD_SECONDS])
    if CONF_MIN_DWELL_SECONDS in merged:
        merged[CONF_MIN_DWELL_SECONDS] = int(merged[CONF_MIN_DWELL_SECONDS])
    if CONF_HANDOFF_WINDOW_SECONDS in merged:
        merged[CONF_HANDOFF_WINDOW_SECONDS] = int(merged[CONF_HANDOFF_WINDOW_SECONDS])
    if CONF_ROUTE_TIMEOUT_SECONDS in merged:
        merged[CONF_ROUTE_TIMEOUT_SECONDS] = int(merged[CONF_ROUTE_TIMEOUT_SECONDS])

    # Direct dict fields (API / programmatic setup)
    for struct_key in (CONF_CAMERAS, CONF_SLOTS, CONF_NEIGHBORS):
        if struct_key in user_input and user_input[struct_key] is not None:
            merged[struct_key] = user_input[struct_key]

    # Optional JSON payload (UI textarea)
    raw_json = user_input.get(CONF_CONFIG_JSON)
    if isinstance(raw_json, str) and raw_json.strip():
        try:
            parsed = json.loads(raw_json)
        except json.JSONDecodeError as err:
            raise ConfigValidationError("invalid_json", str(err)) from err
        if not isinstance(parsed, dict):
            raise ConfigValidationError(
                "invalid_config", "JSON configuration must be an object."
            )
        for struct_key in (CONF_CAMERAS, CONF_SLOTS, CONF_NEIGHBORS):
            if struct_key in parsed:
                merged[struct_key] = parsed[struct_key]

    parse_config(merged)
    return merged


def _format_structured_json(data: dict[str, Any]) -> str:
    payload = {
        CONF_CAMERAS: data.get(CONF_CAMERAS, {}),
        CONF_SLOTS: data.get(CONF_SLOTS, {}),
        CONF_NEIGHBORS: data.get(CONF_NEIGHBORS, {}),
    }
    return json.dumps(payload, indent=2, ensure_ascii=False)


class KameraFlowConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle initial setup of Kamera-Flow."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial configuration step."""
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")

        errors: dict[str, str] = {}
        defaults = _default_options()

        if user_input is not None:
            try:
                options = _extract_structured_config(user_input, defaults)
                title = str(user_input.get(CONF_NAME) or DEFAULT_NAME).strip() or DEFAULT_NAME
                return self.async_create_entry(title=title, data={}, options=options)
            except ConfigValidationError as err:
                errors["base"] = err.error_key

        schema = vol.Schema(
            {
                vol.Required(CONF_NAME, default=DEFAULT_NAME): selector.TextSelector(),
                vol.Required(
                    CONF_SUN_ENTITY,
                    default=defaults[CONF_SUN_ENTITY],
                ): selector.EntitySelector(selector.EntitySelectorConfig(domain="sun")),
                vol.Required(
                    CONF_HOLD_SECONDS,
                    default=defaults[CONF_HOLD_SECONDS],
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=MIN_HOLD_SECONDS,
                        max=MAX_HOLD_SECONDS,
                        step=1,
                        unit_of_measurement="s",
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_MOTION_HOLD_SECONDS,
                    default=defaults[CONF_MOTION_HOLD_SECONDS],
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=1,
                        max=30,
                        step=1,
                        unit_of_measurement="s",
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_MIN_DWELL_SECONDS,
                    default=defaults[CONF_MIN_DWELL_SECONDS],
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=MIN_DWELL_SECONDS,
                        max=MAX_DWELL_SECONDS,
                        step=1,
                        unit_of_measurement="s",
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
                vol.Optional(
                    CONF_CONFIG_JSON,
                    default="",
                ): selector.TextSelector(
                    selector.TextSelectorConfig(multiline=True)
                ),
            }
        )

        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> KameraFlowOptionsFlow:
        """Return the options flow handler."""
        return KameraFlowOptionsFlow()


class KameraFlowOptionsFlow(OptionsFlow):
    """Handle Kamera-Flow options via menu, visual forms, or JSON."""

    def _current_options(self) -> dict[str, Any]:
        merged = _default_options()
        merged.update(self.config_entry.data)
        merged.update(self.config_entry.options)
        return merged

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show options menu (or accept direct API updates)."""
        if user_input is not None and any(
            k in user_input
            for k in (
                CONF_CAMERAS,
                CONF_SLOTS,
                CONF_NEIGHBORS,
                CONF_CONFIG_JSON,
                CONF_HOLD_SECONDS,
                CONF_MIN_DWELL_SECONDS,
                CONF_SUN_ENTITY,
            )
        ):
            try:
                updated = _extract_structured_config(user_input, self._current_options())
                return self.async_create_entry(title="", data=updated)
            except ConfigValidationError:
                pass

        return self.async_show_menu(
            step_id="init",
            menu_options=["general", "add_camera", "add_slot", "edit_json"],
        )

    async def async_step_general(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit global timing and sun entity settings."""
        errors: dict[str, str] = {}
        current = self._current_options()

        if user_input is not None:
            try:
                updated = _extract_structured_config(user_input, current)
                return self.async_create_entry(title="", data=updated)
            except ConfigValidationError as err:
                errors["base"] = err.error_key

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_SUN_ENTITY,
                    default=current.get(CONF_SUN_ENTITY, DEFAULT_SUN_ENTITY),
                ): selector.EntitySelector(selector.EntitySelectorConfig(domain="sun")),
                vol.Required(
                    CONF_HOLD_SECONDS,
                    default=current.get(CONF_HOLD_SECONDS, DEFAULT_HOLD_SECONDS),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=MIN_HOLD_SECONDS,
                        max=MAX_HOLD_SECONDS,
                        step=1,
                        unit_of_measurement="s",
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_MOTION_HOLD_SECONDS,
                    default=current.get(
                        CONF_MOTION_HOLD_SECONDS, DEFAULT_MOTION_HOLD_SECONDS
                    ),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=1,
                        max=30,
                        step=1,
                        unit_of_measurement="s",
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_MIN_DWELL_SECONDS,
                    default=current.get(CONF_MIN_DWELL_SECONDS, DEFAULT_MIN_DWELL_SECONDS),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=MIN_DWELL_SECONDS,
                        max=MAX_DWELL_SECONDS,
                        step=1,
                        unit_of_measurement="s",
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_HANDOFF_WINDOW_SECONDS,
                    default=current.get(
                        CONF_HANDOFF_WINDOW_SECONDS, DEFAULT_HANDOFF_WINDOW_SECONDS
                    ),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=2,
                        max=60,
                        step=1,
                        unit_of_measurement="s",
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_ROUTE_TIMEOUT_SECONDS,
                    default=current.get(
                        CONF_ROUTE_TIMEOUT_SECONDS, DEFAULT_ROUTE_TIMEOUT_SECONDS
                    ),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=10,
                        max=300,
                        step=5,
                        unit_of_measurement="s",
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
            }
        )
        return self.async_show_form(step_id="general", data_schema=schema, errors=errors)

    async def async_step_edit_json(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit full cameras, slots, and neighbors configuration as JSON."""
        errors: dict[str, str] = {}
        current = self._current_options()

        if user_input is not None:
            try:
                updated = _extract_structured_config(user_input, current)
                return self.async_create_entry(title="", data=updated)
            except ConfigValidationError as err:
                errors["base"] = err.error_key

        default_json = (
            user_input[CONF_CONFIG_JSON]
            if user_input and CONF_CONFIG_JSON in user_input
            else _format_structured_json(current)
        )
        schema = vol.Schema(
            {
                vol.Required(CONF_CONFIG_JSON, default=default_json): selector.TextSelector(
                    selector.TextSelectorConfig(multiline=True)
                )
            }
        )
        return self.async_show_form(
            step_id="edit_json", data_schema=schema, errors=errors
        )

    async def async_step_add_camera(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Add or update a camera visually."""
        errors: dict[str, str] = {}
        current = self._current_options()

        if user_input is not None:
            cam_name = str(user_input["camera_name"]).strip()
            cam_key = str(user_input.get("camera_key") or "").strip() or slugify(cam_name)
            sensors: dict[str, list[str]] = {}
            for det_type, field in (
                ("person", "person_sensors"),
                ("vehicle", "vehicle_sensors"),
                ("animal", "animal_sensors"),
                ("package", "package_sensors"),
                ("doorbell", "doorbell_sensors"),
                ("motion", "motion_sensors"),
            ):
                vals = list(user_input.get(field) or [])
                if vals:
                    sensors[det_type] = vals

            cameras = dict(current.get(CONF_CAMERAS, {}))
            cameras[cam_key] = {"name": cam_name, "sensors": sensors}
            updated = dict(current)
            updated[CONF_CAMERAS] = cameras
            try:
                parse_config(updated)
                return self.async_create_entry(title="", data=updated)
            except ConfigValidationError as err:
                errors["base"] = err.error_key

        schema = vol.Schema(
            {
                vol.Required("camera_name"): selector.TextSelector(),
                vol.Optional("camera_key", default=""): selector.TextSelector(),
                vol.Optional("person_sensors", default=[]): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="binary_sensor", multiple=True)
                ),
                vol.Optional("vehicle_sensors", default=[]): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="binary_sensor", multiple=True)
                ),
                vol.Optional("animal_sensors", default=[]): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="binary_sensor", multiple=True)
                ),
                vol.Optional("package_sensors", default=[]): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="binary_sensor", multiple=True)
                ),
                vol.Optional("doorbell_sensors", default=[]): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="binary_sensor", multiple=True)
                ),
                vol.Optional("motion_sensors", default=[]): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="binary_sensor", multiple=True)
                ),
            }
        )
        return self.async_show_form(
            step_id="add_camera", data_schema=schema, errors=errors
        )

    async def async_step_add_slot(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Add or update a viewing slot visually."""
        errors: dict[str, str] = {}
        current = self._current_options()
        cameras = current.get(CONF_CAMERAS, {})
        cam_options = [
            selector.SelectOptionDict(value=k, label=str(v.get("name") or k))
            for k, v in cameras.items()
        ]

        if not cam_options:
            return self.async_abort(reason="no_cameras")

        if user_input is not None:
            slot_name = str(user_input["slot_name"]).strip()
            slot_id = str(user_input.get("slot_id") or "").strip() or slugify(slot_name)
            cam_list = list(user_input.get("slot_cameras") or [])
            fallback = str(user_input.get("fallback_camera") or (cam_list[0] if cam_list else "")).strip()
            fallback_select = user_input.get("fallback_select_entity")

            slot_cfg: dict[str, Any] = {
                "name": slot_name,
                "cameras": cam_list,
                "fallback_camera": fallback,
            }
            if fallback_select:
                slot_cfg["fallback_select_entity"] = str(fallback_select).strip()

            slots = dict(current.get(CONF_SLOTS, {}))
            slots[slot_id] = slot_cfg
            updated = dict(current)
            updated[CONF_SLOTS] = slots
            try:
                parse_config(updated)
                return self.async_create_entry(title="", data=updated)
            except ConfigValidationError as err:
                errors["base"] = err.error_key

        schema = vol.Schema(
            {
                vol.Required("slot_name"): selector.TextSelector(),
                vol.Optional("slot_id", default=""): selector.TextSelector(),
                vol.Required("slot_cameras"): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=cam_options,
                        multiple=True,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Required("fallback_camera"): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=cam_options,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Optional("fallback_select_entity"): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain=["input_select", "select"])
                ),
            }
        )
        return self.async_show_form(
            step_id="add_slot", data_schema=schema, errors=errors
        )
