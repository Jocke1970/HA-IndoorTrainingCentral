"""Bridge the existing treadmill journal to the shared session lifecycle."""
import logging
import asyncio
import math
from .const import DOMAIN
from .session_manager import KEY
from .device_lifecycle import LOCK_KEY, sync_devices

_LOGGER = logging.getLogger(__name__)


def selected_state(hass):
    manager = hass.data[KEY]
    return hass.data.get(DOMAIN, {}).get((manager.selection or {}).get("machine"))


def select_session_hr(state):
    journal = state.workouts
    if journal.active:
        return
    manager = state.hass.data[KEY]
    selection = manager.selection or {}
    preference = selection.get("heart_rate", "none")
    now = asyncio.get_running_loop().time()
    candidates = []
    for key, band in state.hass.data.get(DOMAIN, {}).items():
        if band.data.get("machine_type") != "heart_rate_monitor":
            continue
        if not manager.allows_connection(key):
            continue
        transport = band.transport
        stamp = getattr(transport, "_hr_at", 0)
        bpm = band.data.get("heart_rate_bpm")
        if (transport.connected and stamp and 0 <= now-stamp <= 10
                and isinstance(bpm, (int,float)) and not isinstance(bpm,bool)
                and math.isfinite(bpm) and 0 < bpm <= 255):
            candidates.append((stamp,key,band))
    eligible = [c for c in candidates if preference == "auto" or c[1] == preference]
    chosen = max(eligible, default=None, key=lambda c:(c[0],c[1]))
    journal.hr_source_id = chosen[1] if chosen else None
    journal.hr_source_name = chosen[2].entry.title if chosen else None


def observe_journal(state):
    manager = state.hass.data[KEY]
    if selected_state(state.hass) is not state:
        return
    journal = state.workouts
    if journal.active:
        manager.observe(state.entry.entry_id, active=True, paused=journal.paused)
    elif manager.phase in ("active", "paused") and (journal.finalizing or journal.error):
        manager.finish(manager.revision)
        state.transport.armed = False
        state.targets.clear()
        if hasattr(state, 'lock_treadmill_control'):
            state.lock_treadmill_control()
        if not journal.finalizing and journal.error:
            manager.finalized(saved=False, error=journal.error)


def journal_finalized(state, saved, error):
    hass = state.hass
    manager = hass.data[KEY]
    if selected_state(hass) is not state:
        return
    if manager.phase in ("active", "paused"):
        manager.finish(manager.revision)
    if manager.phase != "finalizing":
        return
    session_id = manager.session_id
    async def complete():
        async with hass.data[LOCK_KEY]:
            if manager.session_id != session_id or manager.phase != "finalizing":
                return
            try:
                await sync_devices(hass)
            except Exception:
                _LOGGER.exception("ITC device cleanup failed")
                manager.finalized(saved=False, error="Device cleanup failed; archive may already exist")
                return
            manager.finalized(saved=saved, error=error)
    hass.async_create_task(complete())


def finish_selected(hass, revision):
    manager = hass.data[KEY]
    state = selected_state(hass)
    if state is None or not hasattr(state, "workouts"):
        raise ValueError("Selected workout journal unavailable")
    journal = state.workouts
    if not journal.active and not journal.finalizing:
        raise ValueError("No recording to finish; use power off before starting")
    manager.finish(revision)
    state.finish_workout()
    return manager.snapshot()
