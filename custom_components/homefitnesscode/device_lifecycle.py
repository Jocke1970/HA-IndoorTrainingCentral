"""Apply central selection without unloading registered HA devices."""
import asyncio
from .const import DOMAIN
from .session_manager import KEY
from .ant_state import HUB_KEY

LOCK_KEY = DOMAIN + "_lifecycle_lock"


async def sync_devices(hass):
    manager = hass.data[KEY]
    states = tuple(hass.data.get(DOMAIN, {}).values())
    # Revoke all unselected control locally before any radio await.
    for state in states:
        if not manager.allows_control(state.entry.entry_id):
            transport = getattr(state, "transport", None)
            if transport is not None:
                transport.armed = False
            if hasattr(state, "lock_treadmill_control"):
                state.lock_treadmill_control()
            if hasattr(state, "targets"):
                state.targets.clear()
            state.async_set_updated_data({**state.data, "armed": False})
    hub = hass.data.get(HUB_KEY)
    if hub is not None:
        await hub.sync_selection()
    # Refresh disconnected entries first so the previous equipment is released
    # before a different device (possibly another protocol of the same trainer).
    for selected in (False, True):
        group = [s for s in states if manager.allows_connection(s.entry.entry_id) == selected]
        if group:
            await asyncio.gather(*(s.async_refresh() for s in group))
