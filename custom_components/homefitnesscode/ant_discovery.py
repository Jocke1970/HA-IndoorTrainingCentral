"""Bounded passive discovery; never interrupt a registered ANT+ channel."""
import asyncio
from .const import DOMAIN
from .ant_state import HUB_KEY
from .ant_receiver import AntReceiver

BUSY_KEY = DOMAIN + "_ant_probe_busy"


def unique_id(identity):
    device, profile, trans = identity
    return f"{'ant_hrm' if profile == 120 else 'ant_fec'}:{device}:{trans}"


def available_devices(samples, configured):
    result = {}
    for identity, sample in sorted(samples.items()):
        device, profile, trans = identity
        if profile not in (17, 120) or not device or not trans:
            continue
        key = unique_id(identity)
        if key in configured:
            continue
        label = f"ANT+ {'HRM' if profile == 120 else 'FE-C'} · ID {device} / {trans}"
        if profile == 120 and sample.get("heart_rate_bpm") is not None:
            label += f" · {sample['heart_rate_bpm']} bpm"
        result[key] = label
    return result


async def discover(hass, seconds=12):
    hub = hass.data.get(HUB_KEY)
    if hass.data.get(BUSY_KEY) or (hub and (hub.members or
            (hub.receiver and hub.receiver.thread and hub.receiver.thread.is_alive()))):
        return {}, "ant_busy"
    # No await between ownership check and reservation.
    hass.data[BUSY_KEY] = True
    samples = {}
    receiver = None
    def received(identity, sample):
        if identity in samples or len(samples) < 64:
            samples[identity] = {**samples.get(identity, {}), **sample}
    error = None
    try:
        receiver = AntReceiver(asyncio.get_running_loop(), received)
        receiver.start()
        for _ in range(seconds):
            await asyncio.sleep(1)
            if receiver.status.startswith("error:"):
                error = "ant_usb_error"
                break
        if receiver.status != "receiving":
            error = "ant_usb_error"
    finally:
        try:
            if receiver:
                await receiver.stop()
        finally:
            hass.data[BUSY_KEY] = bool(receiver and receiver.thread and receiver.thread.is_alive())
    if hass.data[BUSY_KEY] or (receiver and receiver.status.startswith('error:')):
        error = 'ant_usb_error'
    return ({}, error) if error else (samples, None)
