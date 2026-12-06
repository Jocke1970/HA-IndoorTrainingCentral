"""Training preparation profiles; no runtime control or broadcasting."""
import asyncio
from uuid import uuid4
import voluptuous
from homeassistant.components import websocket_api
from homeassistant.core import callback
from homeassistant.helpers.storage import Store
from .const import DOMAIN
from .session_profiles import normalize_profile
from .ws_devices import inventory, training_busy

KEY = DOMAIN + ".training_profiles"


def edit_profiles(data, action, msg, devices):
    """Pure storage mutation, returning a new document."""
    profiles = {p["id"]: dict(p) for p in data.get("profiles", [])}
    default = data.get("default")
    selected = data.get("selected")
    key = msg.get("profile_id")
    if action in ("update", "duplicate", "delete", "default", "select") and key not in profiles:
        raise ValueError("Unknown training profile")
    if action in ("create", "update", "duplicate"):
        value = msg.get("profile")
        if action == "duplicate":
            value = {**profiles[key], "name": profiles[key]["name"][:70] + " (copy)"}
        profile = normalize_profile(value, devices)
        if action != "update":
            if len(profiles) >= 100:
                raise ValueError("Profile limit reached")
            key = uuid4().hex
        profiles[key] = {**profile, "id": key}
    elif action == "delete":
        del profiles[key]
        if default == key:
            default = None
        if selected == key:
            selected = None
    elif action == "default":
        default = key
    elif action == "select":
        normalize_profile(profiles[key], devices)
        selected = key
    else:
        raise ValueError("Invalid profile action")
    return {"profiles": list(profiles.values()), "default": default, "selected": selected}


@websocket_api.require_admin
@websocket_api.websocket_command({
    voluptuous.Required("type"): "homefitnesscode/training_profiles",
    voluptuous.Required("action"): str,
    voluptuous.Optional("profile_id"): str,
    voluptuous.Optional("profile"): dict,
})
@websocket_api.async_response
async def ws_profiles(hass, connection, msg):
    if KEY not in hass.data:
        hass.data[KEY] = (Store(hass, 1, KEY), asyncio.Lock())
    store, lock = hass.data[KEY]
    async with lock:
        data = await store.async_load() or {"profiles": [], "default": None, "selected": None}
        action = msg["action"]
        devices = inventory(hass)
        if action != "list":
            if training_busy(hass):
                connection.send_error(msg["id"], "training_busy", "Finish training before changing profiles")
                return
            try:
                data = edit_profiles(data, action, msg, devices)
                await store.async_save(data)
            except (ValueError, OSError) as err:
                connection.send_error(msg["id"], "profile_error", str(err))
                return
        connection.send_result(msg["id"], {**data, "devices": devices, "broadcast_available": False})


@callback
def async_register(hass):
    websocket_api.async_register_command(hass, ws_profiles)
