"""Shared receive-only ANT+ hub and per-sensor HA coordinators."""
import asyncio
import logging
from datetime import timedelta
from types import SimpleNamespace

from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from .ant_channels import AntChannels
from .capture import ProtocolCapture
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)
HUB_KEY = DOMAIN + "_ant_hub"


class AntHub:
    def __init__(self, hass):
        self.hass = hass
        self.members = {}
        self.receiver = None
        self.lock = asyncio.Lock()
        self.reconfiguring = False
        self.generation = 0

    async def attach(self, state):
        async with self.lock:
            self.members[state.identity] = state
            await self.reconfigure()

    async def reconfigure(self):
        if self.receiver and self.receiver.thread and self.receiver.thread.is_alive():
            if set(self.receiver.identities) == set(self.members):
                return
            for state in self.members.values():
                state.transport.connected = state.transport.armed = False
                if hasattr(state, 'invalidate'):
                    state.invalidate()
                state.async_set_updated_data({**state.data, 'connected': False, 'armed': False})
            self.reconfiguring = True
            try:
                await self.receiver.stop()
            finally:
                self.reconfiguring = False
        self.ensure_running()

    def ensure_running(self):
        if self.reconfiguring or not self.members or self.hass.data.get(DOMAIN + '_ant_probe_busy'):
            return
        if self.receiver and self.receiver.thread and self.receiver.thread.is_alive():
            return
        self.generation += 1
        generation = self.generation
        self.receiver = AntChannels(asyncio.get_running_loop(),
                                    lambda identity, sample: self.on_sample(identity, sample) if generation == self.generation else None,
                                    self.members)
        self.receiver.start()

    def on_sample(self, identity, sample):
        state = self.members.get(identity)
        if state is not None and not self.reconfiguring:
            state.receive(sample)

    async def detach(self, state):
        async with self.lock:
            if self.members.get(state.identity) is state:
                self.members.pop(state.identity)
            if not self.members and self.receiver:
                await self.receiver.stop()
            elif self.members:
                await self.reconfigure()

    async def shutdown(self):
        async with self.lock:
            self.members.clear()
            self.generation += 1
            if self.receiver:
                await self.receiver.stop()


class AntHeartRateState(DataUpdateCoordinator):
    def __init__(self, hass, entry, hub):
        super().__init__(hass, _LOGGER, name=f"ANT+ {entry.entry_id}",
                         update_interval=timedelta(seconds=5))
        self.entry = entry
        self.hub = hub
        self.identity = (int(entry.data["ant_device_id"]), 120, int(entry.data["ant_transmission_type"]))
        self.capture = ProtocolCapture()
        self.transport = SimpleNamespace(connected=False, _hr_at=0.0, has_control=False,
                                         armed=False, machine_type="heart_rate_monitor")
        self.data = {"machine_type": "heart_rate_monitor", "protocol": "ant_hrm",
                     "connected": False, "heart_rate_bpm": None, "rr_interval_ms": None}

    def receive(self, sample):
        bpm = sample.get("heart_rate_bpm")
        self.transport.connected = bpm is not None
        self.transport._hr_at = asyncio.get_running_loop().time() if bpm is not None else 0.0
        self.async_set_updated_data({**self.data, **sample, "connected": self.transport.connected})
        if bpm is not None:
            for state in tuple(self.hass.data.get(DOMAIN, {}).values()):
                if state.data.get("machine_type") == "treadmill" and hasattr(state, "workouts"):
                    state.workouts.record_heart_rate(self.entry.entry_id, bpm, sample.get("rr_interval_ms"))

    async def _async_update_data(self):
        self.hub.ensure_running()
        now = asyncio.get_running_loop().time()
        if not self.transport._hr_at or now - self.transport._hr_at > 10:
            self.transport.connected = False
            return {**self.data, "connected": False, "heart_rate_bpm": None, "rr_interval_ms": None}
        return self.data

    async def shutdown(self):
        await self.hub.detach(self)
