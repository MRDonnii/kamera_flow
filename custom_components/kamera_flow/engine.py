"""Pure Python camera-director engine for Kamera-Flow (no Home Assistant dependency)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from .const import (
    CRITICAL_PRIORITY,
    DETECTION_PRIORITIES,
    IDLE_ROUTE_LABEL,
    MAJOR_PRIORITY_DELTA,
    SMART_PRIORITY_THRESHOLD,
    VEHICLE_DETECTION_TYPES,
)
from .models import KameraFlowConfig, SlotConfig

_ACTIVE_STATES = frozenset({"on", "true", "detected", "1", "open", "yes"})
_MAX_ROUTE_LENGTH = 12


def get_detection_priority(detection_type: str) -> int:
    """Return priority weight for a detection type."""
    return DETECTION_PRIORITIES.get(detection_type.lower(), SMART_PRIORITY_THRESHOLD)


def is_sensor_active(value: Any) -> bool:
    """Interpret a sensor state value as active/inactive."""
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in _ACTIVE_STATES


@dataclass(slots=True)
class CameraRuntimeState:
    """Mutable runtime state for a single camera."""

    key: str
    name: str
    phase: str = "idle"  # idle | active | cooldown
    priority: int = 0
    active_detection: str | None = None
    active_detections: list[str] = field(default_factory=list)
    last_active_at: float | None = None
    last_smart_at: float | None = None
    last_motion_at: float | None = None
    activated_at: float | None = None
    cooldown_until: float | None = None

    def hold_remaining(self, now: float) -> float:
        """Return remaining cooldown seconds, rounded to 1 decimal."""
        if self.phase != "cooldown" or self.cooldown_until is None:
            return 0.0
        return max(0.0, round(self.cooldown_until - now, 1))


@dataclass(slots=True)
class SlotDecision:
    """Current evaluated decision for a viewing slot."""

    slot_id: str
    slot_name: str
    selected_camera: str
    state_phase: str  # active | cooldown | fallback | secondary_fallback | pinned
    reason: str
    priority: int = 0
    active_detection: str | None = None
    hold_remaining_s: float = 0.0
    dwell_remaining_s: float = 0.0
    active_cameras: list[str] = field(default_factory=list)
    last_handoff: str | None = None
    last_switch: str | None = None


@dataclass(slots=True)
class _SlotInternal:
    """Internal tracking state for a slot."""

    selected_camera: str
    state_phase: str
    last_switch_at: float = 0.0
    last_switch_iso: str | None = None
    last_handoff: str | None = None
    pin_camera: str | None = None
    pin_until: float | None = None  # None means indefinite until reset_slot


@dataclass(slots=True)
class EngineSnapshot:
    """Complete snapshot produced by KameraFlowEngine.evaluate()."""

    slots: dict[str, SlotDecision]
    cameras: dict[str, CameraRuntimeState]
    active_route_keys: list[str]
    active_route_names: list[str]
    active_route_text: str
    active_camera_count: int
    last_handoff: str | None
    needs_tick: bool
    route_timeout_remaining_s: float | None
    filtered_vehicle_count: int = 0


class KameraFlowEngine:
    """Intelligent multi-slot camera director with cooldown, anti-ping-pong and spatial handoff."""

    def __init__(self, config: KameraFlowConfig) -> None:
        self.config = config
        self.enabled: bool = True
        self.daylight_motion: bool = True
        self.sun_above_horizon: bool = True
        self.parked_vehicle_filter: bool = config.parked_vehicle_filter

        self._cameras: dict[str, CameraRuntimeState] = {
            key: CameraRuntimeState(key=key, name=cam.name)
            for key, cam in config.cameras.items()
        }
        self._slots: dict[str, _SlotInternal] = {
            slot_id: _SlotInternal(
                selected_camera=slot.fallback_camera,
                state_phase="fallback",
            )
            for slot_id, slot in config.slots.items()
        }
        self._route: list[str] = []
        self._last_route_activity_at: float | None = None
        self._last_handoff: str | None = None
        self._last_snapshot: EngineSnapshot | None = None
        self._filtered_vehicle_count: int = 0
        self._filtered_vehicle_cameras: set[str] = set()

    @property
    def allow_motion(self) -> bool:
        """Return True if raw motion detections are currently allowed."""
        return self.daylight_motion and self.sun_above_horizon

    @property
    def filtered_vehicle_count(self) -> int:
        """Return number of vehicle detections ignored by the parked-vehicle filter."""
        return self._filtered_vehicle_count

    @property
    def hold_seconds(self) -> float:
        """Configured smart detection cooldown duration."""
        return self.config.hold_seconds

    @hold_seconds.setter
    def hold_seconds(self, value: float) -> None:
        self.config.hold_seconds = max(1.0, float(value))

    @property
    def min_dwell_seconds(self) -> float:
        """Configured minimum dwell time before non-urgent camera switches."""
        return self.config.min_dwell_seconds

    @min_dwell_seconds.setter
    def min_dwell_seconds(self, value: float) -> None:
        self.config.min_dwell_seconds = max(0.0, float(value))

    def get_camera_state(self, camera_key: str) -> CameraRuntimeState | None:
        """Return current runtime state for a camera."""
        return self._cameras.get(camera_key)

    def get_slot_decision(self, slot_id: str) -> SlotDecision | None:
        """Return the latest decision for a slot."""
        if self._last_snapshot is None:
            return None
        return self._last_snapshot.slots.get(slot_id)

    def pin_camera(
        self,
        slot_id: str,
        camera_key: str,
        duration_seconds: float | None = None,
        now: float = 0.0,
    ) -> None:
        """Temporarily pin a slot to a specific camera."""
        if slot_id not in self.config.slots:
            raise KeyError(f"Unknown slot '{slot_id}'")
        if camera_key not in self.config.cameras:
            raise KeyError(f"Unknown camera '{camera_key}'")
        slot_state = self._slots[slot_id]
        slot_state.pin_camera = camera_key
        if duration_seconds is not None and duration_seconds > 0:
            slot_state.pin_until = now + float(duration_seconds)
        else:
            slot_state.pin_until = None

    def reset_slot(self, slot_id: str) -> None:
        """Clear any pin/override on a slot and reset dwell timer."""
        if slot_id not in self.config.slots:
            raise KeyError(f"Unknown slot '{slot_id}'")
        slot_state = self._slots[slot_id]
        slot_state.pin_camera = None
        slot_state.pin_until = None
        slot_state.last_switch_at = -1e9

    def needs_tick(self) -> bool:
        """Return True if any camera is active/cooldown or any slot is pinned."""
        if any(cam.phase in ("active", "cooldown") for cam in self._cameras.values()):
            return True
        return any(slot.pin_camera is not None for slot in self._slots.values())

    def evaluate(
        self,
        now: float,
        sensor_states: Mapping[str, Any],
        entity_states: Mapping[str, Any] | None = None,
        wall_now: datetime | None = None,
    ) -> EngineSnapshot:
        """Run one full evaluation step at monotonic timestamp `now`."""
        all_states = entity_states if entity_states is not None else sensor_states
        now_iso = (wall_now or datetime.now(UTC)).isoformat()

        prev_phases = {key: cam.phase for key, cam in self._cameras.items()}
        self._update_camera_states(now, sensor_states)
        handoff_targets = self._update_handoffs_and_route(now, prev_phases)

        all_quiet = all(cam.phase == "idle" for cam in self._cameras.values())
        slot_decisions: dict[str, SlotDecision] = {}

        for slot_id, slot_cfg in self.config.slots.items():
            decision = self._evaluate_slot(
                now=now,
                now_iso=now_iso,
                slot_cfg=slot_cfg,
                all_states=all_states,
                all_quiet=all_quiet,
                handoff_targets=handoff_targets,
            )
            slot_decisions[slot_id] = decision

        route_names = [self._cameras[k].name for k in self._route if k in self._cameras]
        route_text = " → ".join(route_names) if route_names else IDLE_ROUTE_LABEL
        active_count = sum(
            1 for cam in self._cameras.values() if cam.phase in ("active", "cooldown")
        )

        route_timeout_remaining: float | None = None
        if self._route and all_quiet and self._last_route_activity_at is not None:
            route_timeout_remaining = max(
                0.0,
                self.config.route_timeout_seconds - (now - self._last_route_activity_at),
            )

        snapshot = EngineSnapshot(
            slots=slot_decisions,
            cameras={
                key: CameraRuntimeState(
                    key=cam.key,
                    name=cam.name,
                    phase=cam.phase,
                    priority=cam.priority,
                    active_detection=cam.active_detection,
                    active_detections=list(cam.active_detections),
                    last_active_at=cam.last_active_at,
                    last_smart_at=cam.last_smart_at,
                    last_motion_at=cam.last_motion_at,
                    activated_at=cam.activated_at,
                    cooldown_until=cam.cooldown_until,
                )
                for key, cam in self._cameras.items()
            },
            active_route_keys=list(self._route),
            active_route_names=route_names,
            active_route_text=route_text,
            active_camera_count=active_count,
            last_handoff=self._last_handoff,
            needs_tick=self.needs_tick(),
            route_timeout_remaining_s=route_timeout_remaining,
            filtered_vehicle_count=self._filtered_vehicle_count,
        )
        self._last_snapshot = snapshot
        return snapshot

    def _update_camera_states(self, now: float, sensor_states: Mapping[str, Any]) -> None:
        allow_motion = self.allow_motion
        for cam_key, cam_cfg in self.config.cameras.items():
            cam = self._cameras[cam_key]
            active_dets: list[tuple[int, str]] = []

            # Always track raw motion timestamps (even at night) to verify moving vehicles
            motion_entity_ids = cam_cfg.sensors.get("motion", [])
            has_motion_sensor = bool(motion_entity_ids)
            motion_active_now = any(
                is_sensor_active(sensor_states.get(eid)) for eid in motion_entity_ids
            )
            if motion_active_now:
                cam.last_motion_at = now

            vehicle_has_motion = (
                not self.parked_vehicle_filter
                or not has_motion_sensor
                or motion_active_now
                or (
                    cam.last_motion_at is not None
                    and (now - cam.last_motion_at) <= self.config.vehicle_motion_grace_seconds
                )
            )
            filtered_vehicle_on_cam = False

            for det_type, entity_ids in cam_cfg.sensors.items():
                prio = get_detection_priority(det_type)
                if prio < SMART_PRIORITY_THRESHOLD and not allow_motion:
                    continue
                if any(is_sensor_active(sensor_states.get(eid)) for eid in entity_ids):
                    if det_type in VEHICLE_DETECTION_TYPES and not vehicle_has_motion:
                        filtered_vehicle_on_cam = True
                        continue
                    active_dets.append((prio, det_type))

            if filtered_vehicle_on_cam:
                if cam_key not in self._filtered_vehicle_cameras:
                    self._filtered_vehicle_cameras.add(cam_key)
                    self._filtered_vehicle_count += 1
            else:
                self._filtered_vehicle_cameras.discard(cam_key)

            if active_dets:
                active_dets.sort(key=lambda item: (-item[0], item[1]))
                top_prio, top_det = active_dets[0]
                if cam.phase != "active":
                    cam.activated_at = now
                cam.phase = "active"
                cam.priority = top_prio
                cam.active_detection = top_det
                cam.active_detections = [det for _, det in active_dets]
                cam.last_active_at = now
                if top_prio >= SMART_PRIORITY_THRESHOLD:
                    cam.last_smart_at = now
                cam.cooldown_until = None
                continue

            # No valid detection currently active
            cam.active_detections = []
            if cam.phase == "active":
                if not allow_motion and cam.priority < SMART_PRIORITY_THRESHOLD:
                    self._set_camera_idle(cam)
                else:
                    cam.phase = "cooldown"
                    if cam.priority >= SMART_PRIORITY_THRESHOLD:
                        cam.cooldown_until = now + self.config.hold_seconds
                    else:
                        motion_until = now + self.config.motion_hold_seconds
                        if cam.last_smart_at is not None:
                            smart_until = cam.last_smart_at + self.config.hold_seconds
                            cam.cooldown_until = max(motion_until, smart_until)
                        else:
                            cam.cooldown_until = motion_until
            elif cam.phase == "cooldown" and (
                (not allow_motion and cam.priority < SMART_PRIORITY_THRESHOLD)
                or (cam.cooldown_until is not None and now >= cam.cooldown_until)
            ):
                self._set_camera_idle(cam)

    @staticmethod
    def _set_camera_idle(cam: CameraRuntimeState) -> None:
        cam.phase = "idle"
        cam.priority = 0
        cam.active_detection = None
        cam.active_detections = []
        cam.cooldown_until = None

    def _update_handoffs_and_route(
        self, now: float, prev_phases: Mapping[str, str]
    ) -> dict[str, set[str]]:
        """Update active route and return mapping {from_cam: {to_cam, ...}} of active handoffs."""
        any_busy = any(cam.phase in ("active", "cooldown") for cam in self._cameras.values())
        if (
            not any_busy
            and self._route
            and self._last_route_activity_at is not None
            and (now - self._last_route_activity_at) >= self.config.route_timeout_seconds
        ):
            self._route = []
            self._last_handoff = None
            self._last_route_activity_at = None

        if any_busy:
            self._last_route_activity_at = now

        handoff_targets: dict[str, set[str]] = {}
        newly_active = [
            cam
            for key, cam in self._cameras.items()
            if cam.phase == "active" and prev_phases.get(key) != "active"
        ]
        newly_active.sort(key=lambda c: (-c.priority, c.key))

        # Check newly active cameras receiving handoff from a neighbor in cooldown / recent window
        for cam_b in newly_active:
            matched_source: CameraRuntimeState | None = None
            for cam_a_key, neighbor_list in self.config.neighbors.items():
                if cam_b.key not in neighbor_list:
                    continue
                cam_a = self._cameras.get(cam_a_key)
                if cam_a is None or cam_a.key == cam_b.key:
                    continue
                within_window = (
                    cam_a.last_active_at is not None
                    and (now - cam_a.last_active_at) <= self.config.handoff_window_seconds
                )
                if cam_a.phase == "cooldown" or (
                    within_window and prev_phases.get(cam_a_key) != "idle"
                ) or (within_window and cam_a_key in self._route[-2:]):
                    # Motion cannot hand off over smart detection
                    if cam_b.priority < SMART_PRIORITY_THRESHOLD and cam_a.priority >= SMART_PRIORITY_THRESHOLD:
                        continue
                    handoff_targets.setdefault(cam_a.key, set()).add(cam_b.key)
                    if matched_source is None or (
                        self._route and cam_a.key == self._route[-1]
                    ):
                        matched_source = cam_a

            if matched_source is not None:
                self._record_handoff(matched_source, cam_b)
            elif not self._route:
                self._route = [cam_b.key]

        # Also detect when A enters cooldown while neighbor B is already active (started recently)
        for cam_a_key, neighbor_list in self.config.neighbors.items():
            cam_a = self._cameras.get(cam_a_key)
            if cam_a is None:
                continue
            if cam_a.phase == "cooldown" and prev_phases.get(cam_a_key) == "active":
                for cam_b_key in neighbor_list:
                    cam_b = self._cameras.get(cam_b_key)
                    if cam_b is None or cam_b.phase != "active":
                        continue
                    if (
                        cam_b.priority < SMART_PRIORITY_THRESHOLD
                        and cam_a.priority >= SMART_PRIORITY_THRESHOLD
                    ):
                        continue
                    if (
                        cam_b.activated_at is not None
                        and (now - cam_b.activated_at) <= self.config.handoff_window_seconds
                    ):
                        handoff_targets.setdefault(cam_a_key, set()).add(cam_b_key)
                        if not self._route or self._route[-1] != cam_b_key:
                            self._record_handoff(cam_a, cam_b)

        return handoff_targets

    def _record_handoff(
        self, cam_a: CameraRuntimeState, cam_b: CameraRuntimeState
    ) -> None:
        self._last_handoff = f"{cam_a.name} → {cam_b.name}"
        if not self._route:
            self._route = [cam_a.key, cam_b.key]
        else:
            if cam_a.key != self._route[-1]:
                self._route.append(cam_a.key)
            if self._route[-1] != cam_b.key:
                self._route.append(cam_b.key)
        if len(self._route) > _MAX_ROUTE_LENGTH:
            self._route = self._route[-_MAX_ROUTE_LENGTH:]

    def _resolve_primary_fallback(
        self, slot_cfg: SlotConfig, all_states: Mapping[str, Any]
    ) -> str:
        if slot_cfg.fallback_select_entity:
            raw_val = all_states.get(slot_cfg.fallback_select_entity)
            if raw_val is not None:
                candidate = str(raw_val).strip()
                if candidate in self.config.cameras:
                    return candidate
                candidate_lower = candidate.lower()
                for cam_key, cam in self._cameras.items():
                    if cam.name.lower() == candidate_lower:
                        return cam_key
        return slot_cfg.fallback_camera

    def _is_secondary_fallback_active(
        self,
        slot_cfg: SlotConfig,
        all_states: Mapping[str, Any],
        all_quiet: bool,
    ) -> bool:
        sec = slot_cfg.secondary_fallback
        if sec is None:
            return False
        if sec.only_when_all_quiet and not all_quiet:
            return False
        raw_val = all_states.get(sec.condition_entity)
        if raw_val is None:
            return False
        state_norm = str(raw_val).strip().lower()
        return state_norm in {s.lower() for s in sec.condition_states}

    def _evaluate_slot(
        self,
        now: float,
        now_iso: str,
        slot_cfg: SlotConfig,
        all_states: Mapping[str, Any],
        all_quiet: bool,
        handoff_targets: Mapping[str, set[str]],
    ) -> SlotDecision:
        slot_state = self._slots[slot_cfg.slot_id]
        primary_fallback = self._resolve_primary_fallback(slot_cfg, all_states)

        # Expire pin if duration elapsed
        if slot_state.pin_camera is not None and slot_state.pin_until is not None and now >= slot_state.pin_until:
            slot_state.pin_camera = None
            slot_state.pin_until = None

        active_in_slot = [
            cam_key
            for cam_key in slot_cfg.cameras
            if self._cameras[cam_key].phase in ("active", "cooldown")
        ]

        # 1. Global auto-switch disabled -> force primary fallback
        if not self.enabled:
            self._apply_slot_switch(
                slot_state, primary_fallback, "fallback", now, now_iso, handoff_label=None
            )
            return SlotDecision(
                slot_id=slot_cfg.slot_id,
                slot_name=slot_cfg.name,
                selected_camera=primary_fallback,
                state_phase="fallback",
                reason="disabled",
                active_cameras=active_in_slot,
                last_handoff=slot_state.last_handoff,
                last_switch=slot_state.last_switch_iso,
            )

        # 2. Pinned override
        if slot_state.pin_camera is not None:
            pin_cam = slot_state.pin_camera
            self._apply_slot_switch(
                slot_state, pin_cam, "pinned", now, now_iso, handoff_label=None
            )
            cam_rt = self._cameras.get(pin_cam)
            return SlotDecision(
                slot_id=slot_cfg.slot_id,
                slot_name=slot_cfg.name,
                selected_camera=pin_cam,
                state_phase="pinned",
                reason="pinned",
                priority=cam_rt.priority if cam_rt else 0,
                active_detection=cam_rt.active_detection if cam_rt else None,
                hold_remaining_s=cam_rt.hold_remaining(now) if cam_rt else 0.0,
                active_cameras=active_in_slot,
                last_handoff=slot_state.last_handoff,
                last_switch=slot_state.last_switch_iso,
            )

        # 3. No active or cooldown cameras in this slot -> secondary or primary fallback
        if not active_in_slot:
            if self._is_secondary_fallback_active(slot_cfg, all_states, all_quiet):
                assert slot_cfg.secondary_fallback is not None
                target = slot_cfg.secondary_fallback.camera_key
                self._apply_slot_switch(
                    slot_state, target, "secondary_fallback", now, now_iso, handoff_label=None
                )
                return SlotDecision(
                    slot_id=slot_cfg.slot_id,
                    slot_name=slot_cfg.name,
                    selected_camera=target,
                    state_phase="secondary_fallback",
                    reason="secondary_fallback",
                    active_cameras=[],
                    last_handoff=slot_state.last_handoff,
                    last_switch=slot_state.last_switch_iso,
                )

            self._apply_slot_switch(
                slot_state, primary_fallback, "fallback", now, now_iso, handoff_label=None
            )
            return SlotDecision(
                slot_id=slot_cfg.slot_id,
                slot_name=slot_cfg.name,
                selected_camera=primary_fallback,
                state_phase="fallback",
                reason="fallback",
                active_cameras=[],
                last_handoff=slot_state.last_handoff,
                last_switch=slot_state.last_switch_iso,
            )

        # 4. At least one active/cooldown camera in this slot
        curr_cam_key = slot_state.selected_camera
        holding_live_cam = (
            slot_state.state_phase in ("active", "cooldown")
            and curr_cam_key in active_in_slot
        )
        curr_cam = self._cameras[curr_cam_key] if holding_live_cam else None

        def _candidate_rank(cam_key: str) -> tuple[int, int, int, int, int, int]:
            cam = self._cameras[cam_key]
            is_critical = 1 if cam.priority >= CRITICAL_PRIORITY else 0
            is_handoff = (
                curr_cam is not None
                and curr_cam.phase == "cooldown"
                and cam.phase == "active"
                and (
                    cam_key in handoff_targets.get(curr_cam.key, set())
                    or cam_key in self.config.neighbors.get(curr_cam.key, [])
                )
                and (
                    cam.priority >= SMART_PRIORITY_THRESHOLD
                    or curr_cam.priority < SMART_PRIORITY_THRESHOLD
                )
            )
            is_active = 1 if cam.phase == "active" else 0
            is_current = 1 if (holding_live_cam and cam_key == curr_cam_key) else 0
            return (
                is_critical,
                1 if is_handoff else 0,
                cam.priority,
                is_active,
                is_current,
                -slot_cfg.cameras.index(cam_key),
            )

        best_key = max(active_in_slot, key=_candidate_rank)
        best_cam = self._cameras[best_key]

        chosen_key = best_key
        reason = best_cam.active_detection or best_cam.phase
        handoff_label: str | None = None

        if curr_cam is not None and best_key != curr_cam.key:
            is_neighbor_handoff = (
                curr_cam.phase == "cooldown"
                and best_cam.phase == "active"
                and best_key in self.config.neighbors.get(curr_cam.key, [])
            )
            # Raw motion can NEVER steal focus from a higher priority camera
            if (
                best_cam.priority < SMART_PRIORITY_THRESHOLD
                and curr_cam.priority >= SMART_PRIORITY_THRESHOLD
            ):
                chosen_key = curr_cam.key
                reason = curr_cam.active_detection or curr_cam.phase
            else:
                dwell_elapsed = now - slot_state.last_switch_at
                can_bypass_dwell = (
                    best_cam.priority >= CRITICAL_PRIORITY
                    or best_cam.priority >= curr_cam.priority + MAJOR_PRIORITY_DELTA
                    or is_neighbor_handoff
                )
                if dwell_elapsed < self.config.min_dwell_seconds and not can_bypass_dwell:
                    chosen_key = curr_cam.key
                    reason = "min_dwell_hold"
                elif is_neighbor_handoff:
                    reason = "handoff"
                    handoff_label = f"{curr_cam.name} → {best_cam.name}"
        elif curr_cam is not None and best_key == curr_cam.key:
            chosen_key = curr_cam.key
            reason = curr_cam.active_detection or curr_cam.phase

        chosen_cam = self._cameras[chosen_key]
        self._apply_slot_switch(
            slot_state,
            chosen_key,
            chosen_cam.phase,
            now,
            now_iso,
            handoff_label=handoff_label,
        )

        dwell_remaining = 0.0
        if self.config.min_dwell_seconds > 0 and slot_state.state_phase in ("active", "cooldown"):
            dwell_remaining = max(
                0.0,
                round(self.config.min_dwell_seconds - (now - slot_state.last_switch_at), 1),
            )

        return SlotDecision(
            slot_id=slot_cfg.slot_id,
            slot_name=slot_cfg.name,
            selected_camera=chosen_key,
            state_phase=chosen_cam.phase,
            reason=reason,
            priority=chosen_cam.priority,
            active_detection=chosen_cam.active_detection,
            hold_remaining_s=chosen_cam.hold_remaining(now),
            dwell_remaining_s=dwell_remaining,
            active_cameras=active_in_slot,
            last_handoff=slot_state.last_handoff,
            last_switch=slot_state.last_switch_iso,
        )

    @staticmethod
    def _apply_slot_switch(
        slot_state: _SlotInternal,
        camera_key: str,
        new_phase: str,
        now: float,
        now_iso: str,
        handoff_label: str | None,
    ) -> None:
        was_live = slot_state.state_phase in ("active", "cooldown")
        is_live = new_phase in ("active", "cooldown")
        if slot_state.selected_camera != camera_key or (is_live and not was_live):
            slot_state.selected_camera = camera_key
            slot_state.last_switch_at = now
            slot_state.last_switch_iso = now_iso
        slot_state.state_phase = new_phase
        if handoff_label is not None:
            slot_state.last_handoff = handoff_label
