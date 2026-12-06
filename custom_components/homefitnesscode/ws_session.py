"""Session manager API; preparation only until runtime lifecycle is wired."""
import asyncio
import voluptuous
from homeassistant.components import websocket_api
from homeassistant.core import callback
from .session_manager import KEY, SessionManager, ACTIVITIES
from .ws_devices import inventory, training_busy
from .device_lifecycle import LOCK_KEY, sync_devices
from .session_runtime import selected_state, finish_selected


@websocket_api.require_admin
@websocket_api.websocket_command({
    voluptuous.Required("type"): "homefitnesscode/session",
    voluptuous.Required("action"): str,
    voluptuous.Optional("revision"): int,
    voluptuous.Optional("profile"): dict,
    voluptuous.Optional("activity"): str,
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
            state = selected_state(hass)
            if state is None or state.data.get("machine_type") not in ("treadmill", "bike", "rower"):
                raise ValueError("Selected machine does not support recording")
            if not hasattr(state, "workouts") or state.workouts.active or state.workouts.finalizing:
                raise ValueError("Workout journal unavailable or busy")
            preference = manager.selection["heart_rate"]
            state.workouts.hr_preference = None if preference == "auto" else "" if preference == "none" else preference
            state.workouts.machine_type = state.data["machine_type"]
            from .activity import ActivityMonitor
            state.workouts.activity_monitor = ActivityMonitor(state.workouts.machine_type, state.workouts.activity_monitor.idle_seconds)
            state.workouts.activity = msg.get("activity")
            state.workouts._preroll.clear()
            state.workouts._await_stationary = True
            result = manager.ready(revision, msg.get("activity"), devices)
        elif action == "finish":
            result = finish_selected(hass, revision)
        elif action == "retry_save":
            manager._expect(revision, {"save_error"})
            state = selected_state(hass)
            if state is None or not hasattr(state, "workouts"):
                raise ValueError("Workout journal unavailable")
            state.workouts.retry_finalize()
            result = manager.retry_save(revision)
        else:
            raise ValueError("Invalid session action")
    except ValueError as err:
        connection.send_error(msg["id"], "session_error", str(err))
        return
    if action not in ("status", "finish", "retry_save"):
        try:
            await sync_devices(hass)
        except Exception as err:
            connection.send_error(msg["id"], "lifecycle_error", str(err)[:160])
            return
        result = manager.snapshot()
        devices = inventory(hass)
    connection.send_result(msg["id"], {**result, "devices": devices,
        "activities": ACTIVITIES, "runtime_available": True, "recording_machines": ["treadmill", "bike", "rower"],
        "broadcast_available": False})


@callback
def async_register(hass):
    hass.data.setdefault(KEY, SessionManager())
    hass.data.setdefault(LOCK_KEY, asyncio.Lock())
    websocket_api.async_register_command(hass, ws_session)
