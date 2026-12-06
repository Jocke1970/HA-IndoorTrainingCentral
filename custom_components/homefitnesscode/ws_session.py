"""Session manager API; preparation only until runtime lifecycle is wired."""
import asyncio
import probatio
from homeassistant.components import websocket_api
from homeassistant.core import callback
from .session_manager import KEY, SessionManager, ACTIVITIES
from .ws_devices import inventory, training_busy
from .device_lifecycle import LOCK_KEY, sync_devices


@websocket_api.require_admin
@websocket_api.websocket_command({
    probatio.Required("type"): "homefitnesscode/session",
    probatio.Required("action"): str,
    probatio.Optional("revision"): int,
    probatio.Optional("profile"): dict,
    probatio.Optional("activity"): str,
})
@websocket_api.async_response
async def ws_session(hass, connection, msg):
    async with hass.data[LOCK_KEY]:
        await handle_session(hass, connection, msg)


async def handle_session(hass, connection, msg):
    manager = hass.data[KEY]
    action = msg["action"]
    revision = msg.get("revision")
    devices = inventory(hass)
    try:
        if action == "status":
            result = manager.snapshot()
        elif action == "on":
            if training_busy(hass):
                raise ValueError("Finish the existing workout before preparing a session")
            result = manager.power_on(revision)
        elif action == "prepare":
            if training_busy(hass):
                raise ValueError("Equipment is already in use")
            result = manager.prepare(revision, msg.get("profile"), devices)
        elif action == "off":
            if training_busy(hass):
                raise ValueError("Finish the existing workout first")
            result = manager.power_off(revision)
        elif action == "ready":
            # Never advertise a live session until recording and connection
            # lifecycle have been integrated with the manager.
            raise ValueError("Session runtime is not yet available")
        else:
            raise ValueError("Invalid session action")
    except ValueError as err:
        connection.send_error(msg["id"], "session_error", str(err))
        return
    if action != "status":
        try:
            await sync_devices(hass)
        except Exception as err:
            connection.send_error(msg["id"], "lifecycle_error", str(err)[:160])
            return
        result = manager.snapshot()
        devices = inventory(hass)
    connection.send_result(msg["id"], {**result, "devices": devices,
        "activities": ACTIVITIES, "runtime_available": False,
        "broadcast_available": False})


@callback
def async_register(hass):
    hass.data.setdefault(KEY, SessionManager())
    hass.data.setdefault(LOCK_KEY, asyncio.Lock())
    websocket_api.async_register_command(hass, ws_session)
