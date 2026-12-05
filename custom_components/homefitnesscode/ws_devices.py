"""Admin-only device discovery and registration via the existing config flow."""
import asyncio
import probatio
from homeassistant.components import bluetooth, websocket_api
from homeassistant.core import callback
from homeassistant.config_entries import ConfigEntryDisabler
from homeassistant.helpers.storage import Store
from .const import DOMAIN, SERVICE_FTMS, TACX_FEC_SERVICE, SERVICE_HRS
from .ant_discovery import discover, available_devices

CACHE = DOMAIN + "_ui_discovery"
PREFS = DOMAIN + "_device_preferences"


async def preferences(hass):
    if PREFS not in hass.data:
        hass.data[PREFS] = Store(hass, 1, PREFS)
    store = hass.data[PREFS]
    return store, (await store.async_load() or {})


def training_busy(hass):
    for state in hass.data.get(DOMAIN, {}).values():
        if getattr(getattr(state, "workouts", None), "active", False):
            return True
        data = state.data
        if data.get("session_status") == "running" or getattr(getattr(state, "transport", None), "armed", False):
            return True
    return False


def inventory(hass):
    states = hass.data.get(DOMAIN, {})
    return [{"entry_id": e.entry_id, "name": e.title, "profile": e.data.get("profile", "auto"),
             "machine": e.data.get("machine", "auto"), "disabled": e.disabled_by is not None,
             "connected": bool(getattr(getattr(states.get(e.entry_id), "transport", None), "connected", False))}
            for e in hass.config_entries.async_entries(DOMAIN)]


@websocket_api.require_admin
@websocket_api.websocket_command({
    probatio.Required("type"): "homefitnesscode/devices",
    probatio.Required("action"): str,
    probatio.Optional("protocol"): str,
    probatio.Optional("key"): str,
    probatio.Optional("name"): str,
    probatio.Optional("entry_id"): str,
    probatio.Optional("enabled"): bool,
})
@websocket_api.async_response
async def ws_devices(hass, connection, msg):
    action = msg["action"]
    protocol = msg.get("protocol", "all")
    if action not in ("list", "scan", "add", "rename", "enable", "select") or protocol not in ("all", "ble", "ant"):
        connection.send_error(msg["id"], websocket_api.ERR_INVALID_FORMAT, "Invalid device action or protocol")
        return
    if action == "list":
        _, prefs = await preferences(hass)
        connection.send_result(msg["id"], {"registered": inventory(hass), "selected": prefs.get("selected")})
        return
    if action in ("rename", "enable", "select"):
        entry = hass.config_entries.async_get_entry(msg.get("entry_id", ""))
        if entry is None or entry.domain != DOMAIN:
            connection.send_error(msg["id"], "not_found", "Unknown training device")
            return
        if training_busy(hass):
            connection.send_error(msg["id"], "training_busy", "Finish training and disarm control before changing devices")
            return
        if action == "rename":
            name = msg.get("name", "").strip()
            if not name or len(name) > 100 or any(ord(c) < 32 for c in name):
                connection.send_error(msg["id"], "invalid_name", "Invalid device name")
                return
            hass.config_entries.async_update_entry(entry, title=name)
        elif action == "enable":
            if "enabled" not in msg:
                connection.send_error(msg["id"], "invalid_format", "Missing enabled flag")
                return
            await hass.config_entries.async_set_disabled_by(entry.entry_id, None if msg["enabled"] else ConfigEntryDisabler.USER)
        else:
            if entry.disabled_by is not None:
                connection.send_error(msg["id"], "disabled", "Enable the device first")
                return
            store, prefs = await preferences(hass)
            await store.async_save({**prefs, "selected": entry.entry_id})
        _, prefs = await preferences(hass)
        connection.send_result(msg["id"], {"registered": inventory(hass), "selected": prefs.get("selected")})
        return
    if action == "scan":
        if training_busy(hass):
            connection.send_error(msg["id"], "training_busy", "Finish training before scanning")
            return
        configured = {e.unique_id for e in hass.config_entries.async_entries(DOMAIN)}
        found = {}
        error = None
        if protocol in ("all", "ble"):
            for dev in bluetooth.async_discovered_service_info(hass, connectable=True):
                services = {str(s).lower() for s in dev.service_uuids}
                name = dev.name or dev.address
                if dev.address in configured or not (services.intersection({SERVICE_FTMS, TACX_FEC_SERVICE, SERVICE_HRS}) or name.upper().startswith(("HEADWIND", "KICKR HEADWIND"))):
                    continue
                found[dev.address] = {"key": dev.address, "name": name, "protocol": "ble"}
        if protocol in ("all", "ant"):
            samples, error = await discover(hass)
            for key, label in available_devices(samples, configured).items():
                found[key] = {"key": key, "name": label, "protocol": "ant"}
        hass.data[CACHE] = (asyncio.get_running_loop().time(), found)
        connection.send_result(msg["id"], {"registered": inventory(hass), "found": list(found.values()), "ant_error": error})
        return
    timestamp, found = hass.data.get(CACHE, (0, {}))
    key = msg.get("key")
    if key not in found or asyncio.get_running_loop().time() - timestamp > 120:
        connection.send_error(msg["id"], "expired", "Search again before adding the device")
        return
    # Use the normal config entry flow; never manufacture an entry or bypass duplicate checks.
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "itc_discovery"},
        data={"key": key, "name": (msg.get("name") or found[key]["name"])[:100]})
    if result.get("type") != "create_entry":
        connection.send_error(msg["id"], "setup_failed", str(result.get("reason", "Device setup failed")))
        return
    connection.send_result(msg["id"], {"registered": inventory(hass), "added": key})


@callback
def async_register(hass):
    websocket_api.async_register_command(hass, ws_devices)
