"""Explicit, time-limited ANT+ hardware probe from Home Assistant Core."""
import asyncio
import logging

from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from .ant_receiver import AntReceiver
from .const import DOMAIN
from .ant_state import HUB_KEY

_LOGGER = logging.getLogger(__name__)


def register_ant_probe(hass):
    receiver = None
    samples = {}
    timeout = None

    def on_sample(identity, sample):
        key = f"{identity[0]}:{identity[2]}" if identity[1] == 120 else f"{identity[0]}:17:{identity[2]}"
        previous = samples.get(key, {})
        samples[key] = {**previous, **sample, "device_type": identity[1], "device_id": identity[0], "transmission_type": identity[2], "sample_count": previous.get("sample_count", 0) + 1,
                        "last_seen": asyncio.get_running_loop().time(),
                        "last_valid_rr_ms": sample.get("rr_interval_ms") or previous.get("last_valid_rr_ms")}
        if not previous:
            _LOGGER.warning("ANT+ device discovered: %s", key)

    async def stop(_event=None):
        nonlocal receiver, timeout
        if timeout is not None:
            timeout.cancel()
            timeout = None
        if receiver is None or not hass.data.get(DOMAIN + "_ant_probe_busy") or not (receiver.thread and receiver.thread.is_alive()):
            return
        await receiver.stop()
        hass.data[DOMAIN + '_ant_probe_busy'] = bool(receiver and receiver.thread and receiver.thread.is_alive())
        publish()

    def publish():
        hass.states.async_set("sensor.homefitnesscode_ant_probe",
            receiver.status[:255] if receiver else "idle",
            {"devices": dict(samples), "device_count": len(samples)})

    async def finish():
        nonlocal timeout
        try:
            for _ in range(60):
                await asyncio.sleep(1)
                publish()
                if receiver.status.startswith("error:"):
                    break
            await receiver.stop()
            publish()
        finally:
            timeout = None
            hass.data[DOMAIN + '_ant_probe_busy'] = bool(receiver and receiver.thread and receiver.thread.is_alive())

    async def start(_call):
        nonlocal receiver, timeout
        if hass.data.get(DOMAIN + "_ant_probe_busy") or timeout is not None or (receiver and receiver.thread and receiver.thread.is_alive()):
            return
        hub = hass.data.get(HUB_KEY)
        if hub and (hub.members or (hub.receiver and hub.receiver.thread and hub.receiver.thread.is_alive())):
            _LOGGER.warning("ANT+ probe unavailable while permanent sensors own USB receiver")
            return
        samples.clear()
        receiver = AntReceiver(asyncio.get_running_loop(), on_sample)
        hass.data[DOMAIN + '_ant_probe_busy'] = True
        receiver.start()
        publish()
        timeout = hass.async_create_task(finish())

    hass.services.async_register(DOMAIN, "ant_probe_start", start)
    hass.services.async_register(DOMAIN, "ant_probe_stop", stop)
    hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, stop)
    publish()
