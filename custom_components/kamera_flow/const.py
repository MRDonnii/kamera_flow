"""Constants for the Kamera-Flow integration."""

from __future__ import annotations

DOMAIN = "kamera_flow"
NAME = "Kamera-Flow"
VERSION = "0.1.0b2"

PLATFORMS = ["sensor", "number", "switch"]

CONF_CAMERAS = "cameras"
CONF_SLOTS = "slots"
CONF_NEIGHBORS = "neighbors"
CONF_SUN_ENTITY = "sun_entity"
CONF_HOLD_SECONDS = "hold_seconds"
CONF_MOTION_HOLD_SECONDS = "motion_hold_seconds"
CONF_MIN_DWELL_SECONDS = "min_dwell_seconds"
CONF_HANDOFF_WINDOW_SECONDS = "handoff_window_seconds"
CONF_ROUTE_TIMEOUT_SECONDS = "route_timeout_seconds"
CONF_PARKED_VEHICLE_FILTER = "parked_vehicle_filter"
CONF_VEHICLE_MOTION_GRACE_SECONDS = "vehicle_motion_grace_seconds"
CONF_CONFIG_JSON = "config_json"

DEFAULT_NAME = "Kamera-Flow"
DEFAULT_SUN_ENTITY = "sun.sun"
DEFAULT_HOLD_SECONDS = 15
DEFAULT_MOTION_HOLD_SECONDS = 6
DEFAULT_MIN_DWELL_SECONDS = 8
DEFAULT_HANDOFF_WINDOW_SECONDS = 12
DEFAULT_ROUTE_TIMEOUT_SECONDS = 45
DEFAULT_PARKED_VEHICLE_FILTER = True
DEFAULT_VEHICLE_MOTION_GRACE_SECONDS = 4.0

MIN_HOLD_SECONDS = 3
MAX_HOLD_SECONDS = 60
MIN_DWELL_SECONDS = 0
MAX_DWELL_SECONDS = 30

DEFAULT_PIN_DURATION_SECONDS = 60

SERVICE_PIN_CAMERA = "pin_camera"
SERVICE_RESET_SLOT = "reset_slot"

ATTR_SLOT = "slot"
ATTR_CAMERA_KEY = "camera_key"
ATTR_DURATION_SECONDS = "duration_seconds"

IDLE_ROUTE_LABEL = "Stille"

DETECTION_PRIORITIES: dict[str, int] = {
    "doorbell": 100,
    "smoke": 100,
    "co": 100,
    "baby_cry": 100,
    "package": 85,
    "face": 85,
    "license_plate": 85,
    "person": 75,
    "vehicle": 65,
    "car": 65,
    "animal": 45,
    "pet": 45,
    "speaking": 30,
    "audio": 30,
    "object": 30,
    "motion": 15,
}

CRITICAL_PRIORITY = 95
MAJOR_PRIORITY_DELTA = 25
SMART_PRIORITY_THRESHOLD = 30
MOTION_PRIORITY = 15
VEHICLE_DETECTION_TYPES = frozenset({"vehicle", "car"})
