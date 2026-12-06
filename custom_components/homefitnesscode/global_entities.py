"""Global HA state and service controls for the central session manager.

These are deliberately independent of individual equipment config entries.
"""
from homeassistant.core import callback, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from .const import DOMAIN
from .session_manager import KEY
from .device_lifecycle import LOCK_KEY, sync_devices
from .ws_devices import training_busy

SWITCH = "switch.homefitnesscode_itc"
STATUS = "sensor.homefitnesscode_itc_status"
ACTIVITY = "sensor.homefitnesscode_active_activity"
PROFILE = "sensor.homefitnesscode_active_profile"
ACTIVE = "binary_sensor.homefitnesscode_session_active"
BROADCAST = "binary_sensor.homefitnesscode_broadcast_active"


async def set_power(hass, enabled):
    async with hass.data[LOCK_KEY]:
        manager = hass.data[KEY]
        if (manager.phase != "off") == enabled:
            return manager.snapshot()
        if training_busy(hass):
            raise HomeAssistantError("Finish the current workout before changing ITC power")
        try:
            if enabled:
                manager.power_on(manager.revision)
            else:
                manager.power_off(manager.revision)
            await sync_devices(hass)
        except (ValueError, RuntimeError, OSError) as err:
            raise HomeAssistantError(str(err)) from err
        return manager.snapshot()


@callback
def publish(hass):
    manager = hass.data[KEY]
    state = manager.snapshot()
    selection = state["selection"] or {}
    attrs = {"revision": state["revision"], "session_id": state["session_id"]}
    for entity_id, value, name, icon in (
        (SWITCH, "on" if state["enabled"] else "off", "ITC", "mdi:power"),
        (STATUS, state["phase"], "ITC status", "mdi:state-machine"),
        (ACTIVITY, state["activity"] or "none", "ITC active activity", "mdi:run"),
        (PROFILE, selection.get("name") or "none", "ITC active profile", "mdi:account-cog"),
        (ACTIVE, "on" if state["active"] else "off", "ITC session active", "mdi:timer"),
        (BROADCAST, "on" if state["broadcast_active"] else "off", "ITC broadcast active", "mdi:broadcast"),
    ):
        hass.states.async_set(entity_id, value, {**attrs, "friendly_name": name, "icon": icon})


@callback
def async_register(hass):
    """Publish global status and register integration power services."""
    manager = hass.data[KEY]
    manager.subscribe(lambda: publish(hass))
    publish(hass)

    async def turn_on(call: ServiceCall):
        await set_power(hass, True)

    async def turn_off(call: ServiceCall):
        await set_power(hass, False)

    hass.services.async_register(DOMAIN, "turn_on", turn_on)
    hass.services.async_register(DOMAIN, "turn_off", turn_off)
