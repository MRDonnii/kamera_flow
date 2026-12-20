"""Coordinator for Kamera-Flow."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .engine import EngineSnapshot, KameraFlowEngine, SlotDecision
from .models import KameraFlowConfig, parse_config

_LOGGER = logging.getLogger(__name__)


def build_raw_config_from_entry(entry: ConfigEntry) -> dict[str, Any]:
    """Merge entry data and options into a single configuration mapping."""
    merged: dict[str, Any] = dict(entry.data)
    merged.update(entry.options)
    return merged


class KameraFlowCoordinator:
    """Manage KameraFlowEngine, HA state listeners, and adaptive timers."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.signal_name = f"{DOMAIN}_{entry.entry_id}_update"

        raw_cfg = build_raw_config_from_entry(entry)
        self.config: KameraFlowConfig = parse_config(raw_cfg)
        self.engine = KameraFlowEngine(self.config)
        self.snapshot: EngineSnapshot | None = None

        self._unsub_state: Callable[[], None] | None = None
        self._unsub_tick: Callable[[], None] | None = None
        self._unsub_route_timer: Callable[[], None] | None = None

    @property
    def watched_entities(self) -> list[str]:
        """Collect all Home Assistant entity IDs monitored by the engine."""
        entities: set[str] = set()
        for cam in self.config.cameras.values():
            for ent_list in cam.sensors.values():
                entities.update(ent_list)
        if self.config.sun_entity:
            entities.add(self.config.sun_entity)
        for slot in self.config.slots.values():
            if slot.fallback_select_entity:
                entities.add(slot.fallback_select_entity)
            if slot.secondary_fallback is not None:
                entities.add(slot.secondary_fallback.condition_entity)
        return sorted(entities)

    async def async_start(self) -> None:
        """Start listening to entity changes and evaluate initial state."""
        watched = self.watched_entities
        if watched:
            self._unsub_state = async_track_state_change_event(
                self.hass, watched, self._async_on_state_change
            )
        self._evaluate_and_dispatch()

    async def async_stop(self) -> None:
        """Stop all listeners and timers."""
        if self._unsub_state is not None:
            self._unsub_state()
            self._unsub_state = None
        self._cancel_tick()
        self._cancel_route_timer()

    def get_slot_decision(self, slot_id: str) -> SlotDecision | None:
        """Return latest evaluated decision for a slot."""
        if self.snapshot is None:
            return None
        return self.snapshot.slots.get(slot_id)

    def resolve_slot_id(self, slot_ref: str) -> str | None:
        """Resolve slot ID by exact key or case-insensitive display name."""
        key = slot_ref.strip()
        if key in self.config.slots:
            return key
        key_lower = key.lower()
        for slot_id, slot in self.config.slots.items():
            if slot.name.lower() == key_lower or slot_id.lower() == key_lower:
                return slot_id
        return None

    def resolve_camera_key(self, camera_ref: str) -> str | None:
        """Resolve camera key by exact key or case-insensitive display name."""
        key = camera_ref.strip()
        if key in self.config.cameras:
            return key
        key_lower = key.lower()
        for cam_key, cam in self.config.cameras.items():
            if cam.name.lower() == key_lower or cam_key.lower() == key_lower:
                return cam_key
        return None

    async def async_set_enabled(self, enabled: bool) -> None:
        """Enable or disable global auto-switching."""
        self.engine.enabled = bool(enabled)
        self._evaluate_and_dispatch()

    async def async_set_daylight_motion(self, enabled: bool) -> None:
        """Enable or disable raw motion during daylight."""
        self.engine.daylight_motion = bool(enabled)
        self._evaluate_and_dispatch()

    async def async_set_parked_vehicle_filter(self, enabled: bool) -> None:
        """Enable or disable filtering of parked vehicles without motion."""
        self.engine.parked_vehicle_filter = bool(enabled)
        self._evaluate_and_dispatch()

    async def async_set_hold_seconds(self, seconds: float) -> None:
        """Update smart detection cooldown hold duration."""
        self.engine.hold_seconds = seconds
        self._evaluate_and_dispatch()

    async def async_set_min_dwell_seconds(self, seconds: float) -> None:
        """Update minimum dwell duration before non-urgent switches."""
        self.engine.min_dwell_seconds = seconds
        self._evaluate_and_dispatch()

    async def async_pin_camera(
        self, slot_ref: str, camera_ref: str, duration_seconds: float | None = None
    ) -> None:
        """Pin a slot to a camera for an optional duration in seconds."""
        slot_id = self.resolve_slot_id(slot_ref)
        if slot_id is None:
            raise ValueError(f"Ukendt slot '{slot_ref}'")
        cam_key = self.resolve_camera_key(camera_ref)
        if cam_key is None:
            raise ValueError(f"Ukendt kamera '{camera_ref}'")
        self.engine.pin_camera(
            slot_id=slot_id,
            camera_key=cam_key,
            duration_seconds=duration_seconds,
            now=time.monotonic(),
        )
        self._evaluate_and_dispatch()

    async def async_reset_slot(self, slot_ref: str) -> None:
        """Clear any pin on a slot and re-evaluate immediately."""
        slot_id = self.resolve_slot_id(slot_ref)
        if slot_id is None:
            raise ValueError(f"Ukendt slot '{slot_ref}'")
        self.engine.reset_slot(slot_id)
        self._evaluate_and_dispatch()

    @callback
    def _async_on_state_change(self, event: Event) -> None:
        """Re-evaluate immediately when a watched entity changes."""
        self._evaluate_and_dispatch()

    @callback
    def _async_tick(self, _now: Any) -> None:
        """Periodic 1-second tick while cameras are active/cooldown or pinned."""
        self._evaluate_and_dispatch()

    @callback
    def _async_route_timeout(self, _now: Any) -> None:
        """One-shot callback to clear an expired route when house is idle."""
        self._unsub_route_timer = None
        self._evaluate_and_dispatch()

    def _read_entity_states(self) -> tuple[dict[str, Any], bool]:
        """Collect current states for all watched entities and sun horizon state."""
        states: dict[str, Any] = {}
        for entity_id in self.watched_entities:
            st = self.hass.states.get(entity_id)
            states[entity_id] = st.state if st is not None else None

        sun_above = True
        if self.config.sun_entity:
            sun_state = self.hass.states.get(self.config.sun_entity)
            if sun_state is not None:
                sun_above = sun_state.state != "below_horizon"
        return states, sun_above

    @callback
    def _evaluate_and_dispatch(self) -> None:
        entity_states, sun_above = self._read_entity_states()
        self.engine.sun_above_horizon = sun_above

        snapshot = self.engine.evaluate(
            now=time.monotonic(),
            sensor_states=entity_states,
            entity_states=entity_states,
            wall_now=dt_util.utcnow(),
        )
        self.snapshot = snapshot
        self._sync_timers(snapshot)
        async_dispatcher_send(self.hass, self.signal_name)

    def _sync_timers(self, snapshot: EngineSnapshot) -> None:
        if snapshot.needs_tick:
            self._cancel_route_timer()
            if self._unsub_tick is None:
                self._unsub_tick = async_track_time_interval(
                    self.hass, self._async_tick, timedelta(seconds=1)
                )
        else:
            self._cancel_tick()
            if snapshot.route_timeout_remaining_s is not None:
                self._cancel_route_timer()
                delay = max(0.5, snapshot.route_timeout_remaining_s + 0.05)
                self._unsub_route_timer = async_call_later(
                    self.hass, delay, self._async_route_timeout
                )
            else:
                self._cancel_route_timer()

    def _cancel_tick(self) -> None:
        if self._unsub_tick is not None:
            self._unsub_tick()
            self._unsub_tick = None

    def _cancel_route_timer(self) -> None:
        if self._unsub_route_timer is not None:
            self._unsub_route_timer()
            self._unsub_route_timer = None
