"""ANT+ FE-C trainer coordinator. Explicit, capability-gated control only."""
import asyncio
import logging
import math
import time
from datetime import timedelta
from types import SimpleNamespace

from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from .ant_fec import encode_fec_target
from .capture import ProtocolCapture
from .const import DOMAIN, CAP_DEFAULTS
from .session_manager import KEY, connection_allowed, control_allowed
from .workout import WorkoutJournal
from .session_runtime import select_session_hr, observe_journal, journal_finalized

_LOGGER = logging.getLogger(__name__)
REQUEST_CAPABILITIES = bytes([70,255,255,255,255,1,54,1])
REQUEST_STATUS = bytes([70,255,255,255,255,1,71,1])
BITS = {"resistance": 1, "power": 2}


class AntTrainerState(DataUpdateCoordinator):
    def __init__(self, hass, entry, hub):
        super().__init__(hass, _LOGGER, name=f"ANT+ FE-C {entry.entry_id}",
                         update_interval=timedelta(seconds=5))
        self.entry, self.hub = entry, hub
        self.identity = (int(entry.data["ant_device_id"]), 17, int(entry.data["ant_transmission_type"]))
        self.capture = ProtocolCapture()
        self.workouts = WorkoutJournal(hass.config.path('homefitnesscode','sessions'), entry.entry_id, entry.title, 'bike')
        self.workouts.finalized_callback = lambda saved,error: journal_finalized(self,saved,error)
        self.transport = SimpleNamespace(connected=False, armed=False, has_control=False,
                                         machine_type="bike", tacx=None)
        self.data = {"machine_type": "bike", "protocol": "ant_fec", "connected": False,
                     "armed": False, "session_status": "unknown"}
        self.targets = {}
        self.last_seen = 0.0
        self.caps = 0
        self.status = None
        self.status_generation = 0
        self.status_event = asyncio.Event()
        self.command_lock = asyncio.Lock()
        self.request_at = 0.0

    def invalidate(self):
        self.transport.connected = self.transport.armed = self.transport.has_control = False
        self.last_seen = 0.0
        self.caps = 0
        self.status = None
        self.targets.clear()
        self.status_generation += 1
        self.status_event.set()

    def receive(self, sample):
        if any(key in sample for key in ("speed_kmh", "power_w", "resistance_level")):
            if self.last_seen and not self.fresh():
                self.invalidate()
            self.last_seen = time.monotonic()
            self.transport.connected = True
        if "fec_capabilities" in sample:
            self.caps = sample["fec_capabilities"]
            if not self.caps & 3:
                self.transport.armed = False
                self.targets.clear()
            self.transport.has_control = bool(self.caps & 3)
        if "fec_command_status" in sample:
            self.status = (sample["fec_command_page"], sample["fec_command_sequence"], sample["fec_command_status"])
            self.status_generation += 1
            self.status_event.set()
        self.capture.record("rx", "ant_fec", None, decoded=sample, protocol="ant_fec")
        self.async_set_updated_data({**self.data, **sample, "connected": self.transport.connected,
                                     "armed": self.transport.armed})

        if hasattr(self, "workouts"):
            manager = self.hass.data[KEY]
            if manager.allows_recording(self.entry.entry_id):
                select_session_hr(self)
                self.workouts.on_frame("rx", "ant_fec", None, decoded=sample, protocol="ant_fec")
                observe_journal(self)

    def workout_status(self):
        return {**self.workouts.status(), "hr_preference": self.workouts.hr_preference}

    def finish_workout(self):
        self.transport.armed = False
        self.targets.clear()
        self.workouts.close("manual")
        self.async_set_updated_data({**self.data, "armed":False})

    def fresh(self):
        return bool(self.transport.connected and self.last_seen and 0 <= time.monotonic()-self.last_seen <= 5)

    def exclusive(self):
        # Conservative: require any BLE trainer entry to be unloaded, even if
        # its physical identity cannot be matched to the ANT device.
        for state in tuple(self.hass.data.get(DOMAIN, {}).values()):
            if state is self:
                continue
            if state.data.get("machine_type") == "bike" and state.data.get("protocol") != "ant_fec":
                return False
        return True

    def can_target(self, kind):
        return self.fresh() and self.exclusive() and bool(self.caps & BITS.get(kind, 0))

    def limits(self, kind):
        cap = min(float(self.entry.data.get("max_"+kind, CAP_DEFAULTS[kind])),
                  4000 if kind == "power" else 100)
        return 0, max(0, cap), 1 if kind == "power" else .5

    async def command(self, action):
        if not control_allowed(self.hass, self.entry.entry_id):
            raise PermissionError("ITC session control unavailable")
        if action != "arm":
            raise ValueError("FE-C supports local arm only")
        if not self.fresh() or not self.exclusive() or not self.caps & 3:
            raise PermissionError("Fresh FE-C capabilities and exclusive ANT+ trainer control required")
        self.transport.armed = True
        self.async_set_updated_data({**self.data, "armed": True})

    async def _send(self, payload, guard):
        receiver = self.hub.receiver
        if receiver is None:
            raise ConnectionError("ANT+ receiver unavailable")
        self.capture.record("tx", "ant_fec", payload, protocol="ant_fec")
        await receiver.send(self.identity, payload, lambda: self.hub.receiver is receiver and connection_allowed(self.hass, self.entry.entry_id) and guard())

    async def _wait_status(self, generation, deadline):
        while self.status_generation <= generation:
            self.status_event.clear()
            if self.status_generation > generation:
                break
            await asyncio.wait_for(self.status_event.wait(), max(.01, deadline-time.monotonic()))
            if time.monotonic() >= deadline:
                raise TimeoutError("FE-C command status timeout")
        return self.status

    async def set_target(self, kind, value):
        async with self.command_lock:
            if kind not in BITS:
                raise ValueError("Unsupported FE-C target")
            lower, upper, _ = self.limits(kind)
            if not math.isfinite(value) or not lower <= value <= upper:
                raise ValueError("FE-C target outside configured limits")
            guard = lambda: control_allowed(self.hass, self.entry.entry_id) and self.transport.armed and self.can_target(kind)
            if not guard():
                self.transport.armed = False
                self.async_set_updated_data({**self.data, "armed": False})
                raise PermissionError("FE-C control not armed or available")
            payload = encode_fec_target(kind, value)
            try:
                # Read baseline sequence first, so an old success cannot confirm a new command.
                generation = self.status_generation
                await self._send(REQUEST_STATUS, guard)
                baseline = await self._wait_status(generation, time.monotonic()+3)
                if baseline is None:
                    raise ConnectionError("FE-C baseline status unavailable")
                generation = self.status_generation
                await self._send(payload, guard)
                deadline = time.monotonic()+5
                while time.monotonic() < deadline:
                    await self._send(REQUEST_STATUS, guard)
                    result = await self._wait_status(generation, deadline)
                    generation = self.status_generation
                    if result is None or result[0] != payload[0] or result[1] == baseline[1]:
                        continue
                    if result[2] == 4:
                        continue
                    if result[2] != 0:
                        raise ValueError(f"Trainer rejected FE-C command: {result[2]}")
                    if not guard():
                        raise PermissionError("FE-C authorization expired")
                    self.targets[kind] = value
                    self.async_set_updated_data({**self.data, "armed": True})
                    return
                raise TimeoutError("FE-C command not confirmed")
            except BaseException:
                self.transport.armed = False
                self.targets.clear()
                self.async_set_updated_data({**self.data, "armed": False})
                raise

    async def _async_update_data(self):
        self.hub.ensure_running()
        self.workouts.tick()
        observe_journal(self)
        if not self.fresh():
            self.invalidate()
            return {**self.data, "connected": False, "armed": False, "fec_capabilities": None,
                    "speed_kmh": None, "power_w": None, "cadence_rpm": None,
                    "heart_rate_bpm": None, "resistance_level": None,
                    "elapsed_s": None, "distance_km": None}
        if not self.exclusive():
            self.transport.armed = False
            self.targets.clear()
        if not self.caps and time.monotonic()-self.request_at > 10:
            self.request_at = time.monotonic()
            try:
                async with self.command_lock:
                    await self._send(REQUEST_CAPABILITIES, self.fresh)
            except Exception:
                _LOGGER.debug("FE-C capabilities request failed", exc_info=True)
        return {**self.data, "armed": self.transport.armed}

    async def shutdown(self):
        self.invalidate()
        await self.hub.detach(self)
        await self.workouts.shutdown()
