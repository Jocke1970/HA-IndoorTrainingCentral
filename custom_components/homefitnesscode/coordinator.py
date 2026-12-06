"""Connection lifecycle, telemetry and conservative remote-control safety."""
from __future__ import annotations

import logging
import math
import asyncio
from datetime import timedelta
from typing import Any

from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntry

from .const import CAP_DEFAULTS, DOMAIN
from .transport import Transport
from .session_manager import KEY, connection_allowed, control_allowed
from .capture import ProtocolCapture
from .workout import WorkoutJournal
from .session_runtime import observe_journal, journal_finalized, select_session_hr
from .entity_catalog import inferred_machine
from .activity import observed_session_status, ActivityMonitor
from .maintenance import Maintenance
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

_LOGGER = logging.getLogger(__name__)


class HFCState(DataUpdateCoordinator[dict[str, Any]]):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry):
        super().__init__(hass, _LOGGER, name=f"{DOMAIN}_{entry.entry_id}",
                         update_interval=timedelta(seconds=15))
        self.entry = entry
        self.capture = ProtocolCapture()
        self.workouts = WorkoutJournal(hass.config.path("homefitnesscode", "sessions"),
                                       entry.entry_id, entry.title)
        self.workouts.finalized_callback = lambda saved, error: journal_finalized(self, saved, error)
        initial_kind = inferred_machine(dict(entry.data), entry.title)
        self.workouts.machine_type = initial_kind
        if initial_kind in ('bike', 'rower'):
            self.workouts.activity_monitor = ActivityMonitor(initial_kind)
        self.transport = Transport(
            hass, entry.data["address"], initial_kind,
            entry.data.get("profile", "auto"), self._received, self._disconnected,
            capture=self.capture, on_frame=self._journal_frame,
        )
        self.transport.connection_allowed = lambda: connection_allowed(hass, entry.entry_id)
        self.transport.control_allowed = lambda: control_allowed(hass, entry.entry_id)
        self.data = {"connected": False, "armed": False, "session_status": "unknown",
                     "machine_type": initial_kind,
                     "protocol": entry.data.get("profile", "auto")}
        self.targets: dict[str, float] = {}
        self.maintenance = Maintenance()
        self._maintenance_store = Store(hass, 1, f'{DOMAIN}.maintenance.{entry.entry_id}')
        self._maintenance_loaded = False
        self._auto_arm_task = None
        self._auto_arm_attempted = False

    def select_hr_source(self):
        journal = self.workouts
        if journal.active:
            return
        now = asyncio.get_running_loop().time()
        bands = {}
        for key, state in self.hass.data.get(DOMAIN, {}).items():
            if state.data.get("machine_type") != "heart_rate_monitor" or not hasattr(state, "transport"):
                continue
            bpm = state.data.get("heart_rate_bpm")
            stamp = state.transport._hr_at
            if (state.transport.connected and stamp and 0 <= now - stamp <= 10
                    and isinstance(bpm, (int, float)) and not isinstance(bpm, bool)
                    and math.isfinite(bpm) and 0 < bpm <= 255):
                bands[key] = state
        preferred = journal.hr_preference
        selected = (None if preferred == "" else
                    preferred if preferred in bands else
                    min(bands, key=lambda key: (-bands[key].transport._hr_at, key)) if bands else None)
        journal.hr_source_id = selected
        journal.hr_source_name = bands[selected].entry.title if selected else None

    def workout_status(self):
        self.select_hr_source()
        self._sync_treadmill_control()
        return {**self.workouts.status(), "hr_preference": self.workouts.hr_preference}

    def _journal_frame(self, direction, characteristic, payload, **kwargs):
        manager = self.hass.data.get(KEY)
        if not manager or not manager.allows_recording(self.entry.entry_id):
            return
        journal = self.workouts
        if not journal.active and direction == 'rx':
            select_session_hr(self)
        journal.on_frame(direction, characteristic, payload, **kwargs)
        observe_journal(self)

    async def async_prepare_maintenance(self):
        self.maintenance = Maintenance(await self._maintenance_store.async_load())
        self._maintenance_loaded = True

    def _maintenance_snapshot(self):
        return self.maintenance.snapshot(dt_util.now().date())

    def _schedule_maintenance_save(self):
        self._maintenance_store.async_delay_save(lambda: self.maintenance.data, 15)

    async def acknowledge_lubrication(self):
        if self.data.get('machine_type') != 'treadmill' or not self._maintenance_loaded:
            raise ValueError('Treadmill maintenance not available')
        self.maintenance.acknowledge(dt_util.now().date())
        await self._maintenance_store.async_save(self.maintenance.data)
        self.async_set_updated_data({**self.data, **self._maintenance_snapshot()})

    def _can_auto_arm(self):
        transport = self.transport
        return (transport.machine_type == "treadmill" and transport.connected
                and transport.has_control and self.workouts.active
                and not self.workouts.paused
                and self.data.get("session_status") == "running"
                and bool(transport._motion_at)
                and 0 <= asyncio.get_running_loop().time() - transport._motion_at <= 3)

    def lock_treadmill_control(self):
        if self.transport.machine_type != "treadmill":
            return
        self.transport.armed = False
        self._auto_arm_attempted = False
        if self._auto_arm_task and not self._auto_arm_task.done():
            self._auto_arm_task.cancel()
        self.targets.clear()

    async def _auto_arm(self):
        try:
            if not self._can_auto_arm():
                return
            await self.transport.arm()
            if not self._can_auto_arm():
                self.transport.armed = False
            self.async_set_updated_data({**self.data, "armed": self.transport.armed})
        except asyncio.CancelledError:
            self.transport.armed = False
            raise
        except Exception as err:
            self.transport.armed = False
            _LOGGER.debug("Automatic FTMS control request denied: %s", err)
        finally:
            self._auto_arm_task = None

    def _sync_treadmill_control(self):
        if self.transport.machine_type != "treadmill":
            return
        if not self._can_auto_arm():
            self.lock_treadmill_control()
        elif not self.transport.armed and not self._auto_arm_attempted and self._auto_arm_task is None:
            self._auto_arm_attempted = True
            self._auto_arm_task = self.hass.async_create_task(self._auto_arm())

    def _received(self, values: dict[str, Any]) -> None:
        machine = self.transport.machine_type or self.data["machine_type"]
        status = observed_session_status(
            machine, self.data.get("session_status", "unknown"), values
        )
        if machine == 'heart_rate_monitor' and self.transport.connected and 'heart_rate_bpm' in values:
            for state in self.hass.data.get(DOMAIN, {}).values():
                if hasattr(state, 'workouts'):
                    state.workouts.record_heart_rate(self.entry.entry_id, values['heart_rate_bpm'], values.get('rr_interval_ms'))
        maintenance = {}
        if machine == "treadmill" and self._maintenance_loaded:
            if values.get("session_status") in ("paused", "stopped", "safety_stop", "reset"):
                self.maintenance.interrupt()
            elif "speed_kmh" in values:
                self.maintenance.sample(values["speed_kmh"], asyncio.get_running_loop().time(), dt_util.now().date())
            maintenance = self._maintenance_snapshot()
            self._schedule_maintenance_save()
        self.async_set_updated_data({
            **self.data, **values, **maintenance, "connected": self.transport.connected,
            "armed": self.transport.armed, "machine_type": machine,
            "session_status": status,
        })
        if machine == "treadmill":
            self._sync_treadmill_control()
            if self.data.get("armed") != self.transport.armed:
                self.async_set_updated_data({**self.data, "armed": self.transport.armed})

    def finish_workout(self):
        self.workouts.close("manual")
        self.lock_treadmill_control()
        self.async_set_updated_data({**self.data, "armed": self.transport.armed})

    def _disconnected(self) -> None:
        self.maintenance.interrupt()
        if self._maintenance_loaded and self.data.get('machine_type') == 'treadmill':
            self._schedule_maintenance_save()
        self.targets.clear()  # no stale commands after reconnect
        self.workouts.close("bluetooth_disconnected")
        observe_journal(self)
        self.lock_treadmill_control()
        self.async_set_updated_data({
            **self.data, "connected": False, "armed": False,
            "session_status": "disconnected",
        })

    async def _async_update_data(self) -> dict:
        self.workouts.tick()
        observe_journal(self)
        self._sync_treadmill_control()
        if self._maintenance_loaded and self.data.get('machine_type') == 'treadmill':
            self.data = {**self.data, **self._maintenance_snapshot()}
            self._schedule_maintenance_save()
        if not connection_allowed(self.hass, self.entry.entry_id):
            await self.transport.disconnect()
            return {**self.data, "connected": False, "armed": False, "session_status": "disconnected"}
        try:
            await self.transport.connect()
        except Exception as err:
            # Keep config entry installed even if the equipment is off.
            _LOGGER.debug("FTMS waiting for %s: %s", self.entry.data["address"], err)
            return {**self.data, "connected": False, "armed": False, "session_status": "disconnected"}
        connected = self.transport.connected
        if self.transport.machine_type == "heart_rate_monitor" and (not self.transport._hr_at or asyncio.get_running_loop().time() - self.transport._hr_at > 10):
            self.data = {**self.data, "heart_rate_bpm": None, "rr_interval_ms": None}
        return {
            **self.data, "connected": connected,
            "armed": self.transport.armed,
            "machine_type": self.transport.machine_type or self.data["machine_type"],
            "session_status": (
                "ready" if connected and self.data.get("session_status") == "disconnected"
                else self.data.get("session_status", "unknown")
            ),
        }

    def can_target(self, kind: str) -> bool:
        machine = self.transport.machine_type
        relevant = {
            "speed": ("treadmill",),
            "incline": ("treadmill",),
            "resistance": ("bike", "rower"),
            "power": ("bike", "rower"),
        }
        return (machine in relevant[kind] or (machine == "bike" and kind == "incline" and self.transport.tacx is not None)) and self.transport.supports_target(kind)

    def limits(self, kind: str) -> tuple[float, float, float]:
        user_max = float(self.entry.data.get(f"max_{kind}", CAP_DEFAULTS[kind]))
        lower, upper, step = self.transport.ranges.get(kind, (0, user_max, 1))
        upper = max(lower, min(user_max, upper))
        return lower, upper, max(step, 0.1)

    async def set_target(self, kind: str, value: float) -> None:
        if not control_allowed(self.hass, self.entry.entry_id):
            raise PermissionError("ITC session control unavailable")
        if self.transport.machine_type == "treadmill" and not self._can_auto_arm():
            self.lock_treadmill_control()
            raise PermissionError("Active physical treadmill workout required")
        if not self.can_target(kind):
            raise ValueError("This machine does not advertise target control")
        lower, upper, _step = self.limits(kind)
        if not lower <= value <= upper:
            raise ValueError(f"Target must be between {lower} and {upper}")
        await self.transport.target(kind, value)
        self.targets[kind] = value
        self._received({})

    async def command(self, action: str) -> None:
        if not control_allowed(self.hass, self.entry.entry_id):
            raise PermissionError("ITC session control unavailable")
        if action == "arm":
            if self.transport.machine_type == "treadmill" and not self._can_auto_arm():
                raise PermissionError("Physical treadmill workout required")
            await self.transport.arm()
            if self.transport.machine_type == "treadmill" and not self._can_auto_arm():
                self.lock_treadmill_control()
        else:
            await self.transport.session(action)
        session_states = {"start": "running", "pause": "paused", "stop": "stopped"}
        self._received({"session_status": session_states[action]}
                       if action in session_states else {})

    async def shutdown(self) -> None:
        self.lock_treadmill_control()
        await self.transport.disconnect()
        await self.workouts.shutdown()
        if self._maintenance_loaded and self.data.get('machine_type') == 'treadmill':
            await self._maintenance_store.async_save(self.maintenance.data)
