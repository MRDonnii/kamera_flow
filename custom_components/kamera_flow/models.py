"""Data models and configuration parsing for Kamera-Flow."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .const import (
    CONF_CAMERAS,
    CONF_HANDOFF_WINDOW_SECONDS,
    CONF_HOLD_SECONDS,
    CONF_MIN_DWELL_SECONDS,
    CONF_MOTION_HOLD_SECONDS,
    CONF_NEIGHBORS,
    CONF_PARKED_VEHICLE_FILTER,
    CONF_ROUTE_TIMEOUT_SECONDS,
    CONF_SLOTS,
    CONF_SUN_ENTITY,
    CONF_VEHICLE_MOTION_GRACE_SECONDS,
    DEFAULT_HANDOFF_WINDOW_SECONDS,
    DEFAULT_HOLD_SECONDS,
    DEFAULT_MIN_DWELL_SECONDS,
    DEFAULT_MOTION_HOLD_SECONDS,
    DEFAULT_PARKED_VEHICLE_FILTER,
    DEFAULT_ROUTE_TIMEOUT_SECONDS,
    DEFAULT_SUN_ENTITY,
    DEFAULT_VEHICLE_MOTION_GRACE_SECONDS,
)


class ConfigValidationError(ValueError):
    """Raised when Kamera-Flow configuration is invalid."""

    def __init__(self, error_key: str, message: str) -> None:
        super().__init__(message)
        self.error_key = error_key


@dataclass(slots=True)
class CameraConfig:
    """Configuration for a single camera."""

    key: str
    name: str
    sensors: dict[str, list[str]] = field(default_factory=dict)


@dataclass(slots=True)
class SecondaryFallbackConfig:
    """Conditional secondary fallback configuration for a slot."""

    camera_key: str
    condition_entity: str
    condition_states: list[str] = field(default_factory=lambda: ["on"])
    only_when_all_quiet: bool = True


@dataclass(slots=True)
class SlotConfig:
    """Configuration for a camera viewing slot."""

    slot_id: str
    name: str
    cameras: list[str]
    fallback_camera: str
    fallback_select_entity: str | None = None
    secondary_fallback: SecondaryFallbackConfig | None = None


@dataclass(slots=True)
class KameraFlowConfig:
    """Complete configuration for the Kamera-Flow engine."""

    cameras: dict[str, CameraConfig] = field(default_factory=dict)
    slots: dict[str, SlotConfig] = field(default_factory=dict)
    neighbors: dict[str, list[str]] = field(default_factory=dict)
    sun_entity: str = DEFAULT_SUN_ENTITY
    hold_seconds: float = float(DEFAULT_HOLD_SECONDS)
    motion_hold_seconds: float = float(DEFAULT_MOTION_HOLD_SECONDS)
    min_dwell_seconds: float = float(DEFAULT_MIN_DWELL_SECONDS)
    handoff_window_seconds: float = float(DEFAULT_HANDOFF_WINDOW_SECONDS)
    route_timeout_seconds: float = float(DEFAULT_ROUTE_TIMEOUT_SECONDS)
    parked_vehicle_filter: bool = DEFAULT_PARKED_VEHICLE_FILTER
    vehicle_motion_grace_seconds: float = DEFAULT_VEHICLE_MOTION_GRACE_SECONDS


def _normalize_sensor_map(raw_sensors: Any, cam_key: str) -> dict[str, list[str]]:
    if raw_sensors is None:
        return {}
    if not isinstance(raw_sensors, dict):
        raise ConfigValidationError(
            "invalid_config", f"Camera '{cam_key}' sensors must be a mapping."
        )
    normalized: dict[str, list[str]] = {}
    for det_type, entities in raw_sensors.items():
        det_key = str(det_type).strip().lower()
        if not det_key:
            continue
        if isinstance(entities, str):
            ent_list = [entities.strip()] if entities.strip() else []
        elif isinstance(entities, list):
            ent_list = [str(item).strip() for item in entities if str(item).strip()]
        else:
            raise ConfigValidationError(
                "invalid_config",
                f"Camera '{cam_key}' sensor '{det_key}' must be an entity ID or list.",
            )
        if ent_list:
            normalized[det_key] = ent_list
    return normalized


def parse_config(raw: dict[str, Any]) -> KameraFlowConfig:
    """Parse and validate a raw config mapping into a KameraFlowConfig."""
    if not isinstance(raw, dict):
        raise ConfigValidationError("invalid_config", "Configuration must be a mapping.")

    raw_cameras = raw.get(CONF_CAMERAS, {})
    if not isinstance(raw_cameras, dict):
        raise ConfigValidationError("invalid_config", "'cameras' must be a mapping.")

    cameras: dict[str, CameraConfig] = {}
    for cam_key_raw, cam_data in raw_cameras.items():
        cam_key = str(cam_key_raw).strip()
        if not cam_key:
            raise ConfigValidationError("invalid_config", "Camera key cannot be empty.")
        if not isinstance(cam_data, dict):
            raise ConfigValidationError(
                "invalid_config", f"Camera '{cam_key}' config must be a mapping."
            )
        cam_name = str(cam_data.get("name") or cam_key).strip()
        sensors = _normalize_sensor_map(cam_data.get("sensors"), cam_key)
        cameras[cam_key] = CameraConfig(key=cam_key, name=cam_name, sensors=sensors)

    raw_slots = raw.get(CONF_SLOTS, {})
    if not isinstance(raw_slots, dict):
        raise ConfigValidationError("invalid_config", "'slots' must be a mapping.")

    slots: dict[str, SlotConfig] = {}
    for slot_id_raw, slot_data in raw_slots.items():
        slot_id = str(slot_id_raw).strip()
        if not slot_id:
            raise ConfigValidationError("invalid_config", "Slot ID cannot be empty.")
        if not isinstance(slot_data, dict):
            raise ConfigValidationError(
                "invalid_config", f"Slot '{slot_id}' config must be a mapping."
            )
        slot_name = str(slot_data.get("name") or slot_id).strip()
        raw_cam_list = slot_data.get("cameras", [])
        if not isinstance(raw_cam_list, list) or not raw_cam_list:
            raise ConfigValidationError(
                "invalid_config", f"Slot '{slot_id}' must define a non-empty 'cameras' list."
            )
        cam_list = [str(c).strip() for c in raw_cam_list if str(c).strip()]
        for cam_key in cam_list:
            if cam_key not in cameras:
                raise ConfigValidationError(
                    "unknown_camera",
                    f"Slot '{slot_id}' references unknown camera '{cam_key}'.",
                )

        fallback_cam = str(slot_data.get("fallback_camera") or cam_list[0]).strip()
        if fallback_cam not in cameras:
            raise ConfigValidationError(
                "unknown_camera",
                f"Slot '{slot_id}' fallback_camera '{fallback_cam}' is not defined in cameras.",
            )

        fallback_select = slot_data.get("fallback_select_entity")
        if fallback_select is not None:
            fallback_select = str(fallback_select).strip() or None

        sec_raw = slot_data.get("secondary_fallback")
        sec_cfg: SecondaryFallbackConfig | None = None
        if sec_raw is not None:
            if not isinstance(sec_raw, dict):
                raise ConfigValidationError(
                    "invalid_config",
                    f"Slot '{slot_id}' secondary_fallback must be a mapping.",
                )
            sec_cam = str(sec_raw.get("camera_key") or "").strip()
            cond_entity = str(sec_raw.get("condition_entity") or "").strip()
            if not sec_cam or not cond_entity:
                raise ConfigValidationError(
                    "invalid_config",
                    f"Slot '{slot_id}' secondary_fallback requires camera_key and condition_entity.",
                )
            if sec_cam not in cameras:
                raise ConfigValidationError(
                    "unknown_camera",
                    f"Slot '{slot_id}' secondary_fallback references unknown camera '{sec_cam}'.",
                )
            raw_states = sec_raw.get("condition_states", ["on"])
            if isinstance(raw_states, str):
                cond_states = [raw_states.strip()]
            elif isinstance(raw_states, list):
                cond_states = [str(s).strip() for s in raw_states if str(s).strip()]
            else:
                raise ConfigValidationError(
                    "invalid_config",
                    f"Slot '{slot_id}' secondary_fallback condition_states must be a list.",
                )
            sec_cfg = SecondaryFallbackConfig(
                camera_key=sec_cam,
                condition_entity=cond_entity,
                condition_states=cond_states or ["on"],
                only_when_all_quiet=bool(sec_raw.get("only_when_all_quiet", True)),
            )

        slots[slot_id] = SlotConfig(
            slot_id=slot_id,
            name=slot_name,
            cameras=cam_list,
            fallback_camera=fallback_cam,
            fallback_select_entity=fallback_select,
            secondary_fallback=sec_cfg,
        )

    raw_neighbors = raw.get(CONF_NEIGHBORS, {})
    if not isinstance(raw_neighbors, dict):
        raise ConfigValidationError("invalid_config", "'neighbors' must be a mapping.")
    neighbors: dict[str, list[str]] = {}
    for src_raw, targets_raw in raw_neighbors.items():
        src = str(src_raw).strip()
        if src not in cameras:
            raise ConfigValidationError(
                "unknown_camera", f"Neighbors references unknown camera '{src}'."
            )
        if not isinstance(targets_raw, list):
            raise ConfigValidationError(
                "invalid_config", f"Neighbors for '{src}' must be a list."
            )
        clean_targets: list[str] = []
        for tgt_raw in targets_raw:
            tgt = str(tgt_raw).strip()
            if tgt not in cameras:
                raise ConfigValidationError(
                    "unknown_camera",
                    f"Neighbors for '{src}' references unknown camera '{tgt}'.",
                )
            if tgt != src and tgt not in clean_targets:
                clean_targets.append(tgt)
        neighbors[src] = clean_targets

    sun_entity = str(raw.get(CONF_SUN_ENTITY) or DEFAULT_SUN_ENTITY).strip()
    hold_seconds = float(raw.get(CONF_HOLD_SECONDS, DEFAULT_HOLD_SECONDS))
    motion_hold_seconds = float(
        raw.get(CONF_MOTION_HOLD_SECONDS, DEFAULT_MOTION_HOLD_SECONDS)
    )
    min_dwell_seconds = float(raw.get(CONF_MIN_DWELL_SECONDS, DEFAULT_MIN_DWELL_SECONDS))
    handoff_window_seconds = float(
        raw.get(CONF_HANDOFF_WINDOW_SECONDS, DEFAULT_HANDOFF_WINDOW_SECONDS)
    )
    route_timeout_seconds = float(
        raw.get(CONF_ROUTE_TIMEOUT_SECONDS, DEFAULT_ROUTE_TIMEOUT_SECONDS)
    )
    parked_vehicle_filter = bool(
        raw.get(CONF_PARKED_VEHICLE_FILTER, DEFAULT_PARKED_VEHICLE_FILTER)
    )
    vehicle_motion_grace_seconds = max(
        0.0,
        float(
            raw.get(CONF_VEHICLE_MOTION_GRACE_SECONDS, DEFAULT_VEHICLE_MOTION_GRACE_SECONDS)
        ),
    )

    return KameraFlowConfig(
        cameras=cameras,
        slots=slots,
        neighbors=neighbors,
        sun_entity=sun_entity,
        hold_seconds=hold_seconds,
        motion_hold_seconds=motion_hold_seconds,
        min_dwell_seconds=min_dwell_seconds,
        handoff_window_seconds=handoff_window_seconds,
        route_timeout_seconds=route_timeout_seconds,
        parked_vehicle_filter=parked_vehicle_filter,
        vehicle_motion_grace_seconds=vehicle_motion_grace_seconds,
    )
