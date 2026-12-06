"""Global HA state and service controls for the central session manager.

These are deliberately independent of individual equipment config entries.
"""
from homeassistant.core import callback, ServiceCall
from homeassistant.components.switch import SwitchEntity, DATA_COMPONENT as SWITCH_COMPONENT
from homeassistant.components.sensor import SensorEntity, DATA_COMPONENT as SENSOR_COMPONENT
from homeassistant.components.binary_sensor import BinarySensorEntity, DATA_COMPONENT as BINARY_COMPONENT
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


class SessionEntity:
    _attr_should_poll = False

    def __init__(self, manager, entity_id, name, icon, key):
        self.manager = manager
        self.entity_id = entity_id
        self._attr_name = name
        self._attr_icon = icon
        self.key = key

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(self.manager.subscribe(self.async_write_ha_state))

    @property
    def extra_state_attributes(self):
        state = self.manager.snapshot()
        return {"revision": state["revision"], "session_id": state["session_id"]}


class ITCSwitch(SessionEntity, SwitchEntity):
    @property
    def is_on(self):
        return self.manager.phase != "off"

    async def async_turn_on(self, **kwargs):
        await set_power(self.hass, True)

    async def async_turn_off(self, **kwargs):
        await set_power(self.hass, False)


class SessionSensor(SessionEntity, SensorEntity):
    @property
    def native_value(self):
        state = self.manager.snapshot()
        if self.key == "profile":
            return (state["selection"] or {}).get("name") or "none"
        return state.get(self.key) or "none"


class SessionBinary(SessionEntity, BinarySensorEntity):
    @property
    def is_on(self):
        return bool(self.manager.snapshot()[self.key])


async def async_register(hass):
    """Add real HA entities independent of equipment config entries."""
    manager = hass.data[KEY]
    await hass.data[SWITCH_COMPONENT].async_add_entities([
        ITCSwitch(manager, SWITCH, "ITC", "mdi:power", "enabled")])
    await hass.data[SENSOR_COMPONENT].async_add_entities([
        SessionSensor(manager, STATUS, "ITC status", "mdi:state-machine", "phase"),
        SessionSensor(manager, ACTIVITY, "ITC active activity", "mdi:run", "activity"),
        SessionSensor(manager, PROFILE, "ITC active profile", "mdi:account-cog", "profile")])
    await hass.data[BINARY_COMPONENT].async_add_entities([
        SessionBinary(manager, ACTIVE, "ITC session active", "mdi:timer", "active"),
        SessionBinary(manager, BROADCAST, "ITC broadcast active", "mdi:broadcast", "broadcast_active")])

    async def turn_on(call: ServiceCall):
        await set_power(hass, True)

    async def turn_off(call: ServiceCall):
        await set_power(hass, False)

    hass.services.async_register(DOMAIN, "turn_on", turn_on)
    hass.services.async_register(DOMAIN, "turn_off", turn_off)
