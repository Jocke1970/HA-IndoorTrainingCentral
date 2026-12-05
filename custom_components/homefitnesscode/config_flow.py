"""Bluetooth discovery and manual selection of local FTMS equipment."""
from __future__ import annotations

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.components import bluetooth

from .ant_discovery import discover, available_devices
from .const import CAP_DEFAULTS, DOMAIN, MACHINE_OPTIONS, PROFILE_OPTIONS, SERVICE_FTMS, TACX_FEC_SERVICE, SERVICE_HRS


class HomeFitnessCodeConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self):
        self._found_address = None
        self._found_name = None
        self._found_hrs = False

    async def async_step_bluetooth(self, discovery_info):
        self._found_address = discovery_info.address
        services = {str(x).lower() for x in discovery_info.service_uuids}
        self._found_hrs = SERVICE_HRS in services and not services.intersection({SERVICE_FTMS, TACX_FEC_SERVICE})
        self._found_name = discovery_info.name or "FTMS machine"
        await self.async_set_unique_id(self._found_address)
        self._abort_if_unique_id_configured()
        return await self.async_step_confirm()

    async def async_step_confirm(self, user_input=None):
        if user_input is None:
            return self.async_show_form(step_id="confirm",
                                        description_placeholders={"name": self._found_name})
        is_headwind = self._found_name.upper().startswith(("HEADWIND", "KICKR HEADWIND"))
        return self.async_create_entry(
            title=self._found_name,
            data={"address": self._found_address,
                  "profile": "wahoo_headwind" if is_headwind else "ble_hrs" if self._found_hrs else "auto",
                  "machine": "headwind" if is_headwind else "heart_rate_monitor" if self._found_hrs else "auto",
                  **{f"max_{k}": v for k, v in CAP_DEFAULTS.items()}}
        )

    async def async_step_itc_discovery(self, user_input=None):
        """Create an entry from an explicitly selected, recent UI discovery."""
        from .ws_devices import CACHE
        import asyncio
        data = user_input or {}
        key = data.get("key")
        timestamp, found = self.hass.data.get(CACHE, (0, {}))
        if key not in found or asyncio.get_running_loop().time() - timestamp > 120:
            return self.async_abort(reason="ant_no_devices")
        name = str(data.get("name") or found[key]["name"]).strip()[:100]
        if found[key]["protocol"] == "ant":
            profile, device, trans = key.split(":")
            entry = {"name": name, "ant_device_id": int(device), "ant_transmission_type": int(trans)}
            if profile == "ant_hrm":
                return await self.async_step_ant(entry)
            return await self.async_step_ant_trainer({**entry, "max_power": 200, "max_resistance": 10})
        dev = next((d for d in bluetooth.async_discovered_service_info(self.hass, connectable=True)
                    if d.address == key), None)
        if dev is None:
            return self.async_abort(reason="ant_no_devices")
        self._found_address = key
        self._found_name = name or dev.name or key
        services = {str(x).lower() for x in dev.service_uuids}
        self._found_hrs = SERVICE_HRS in services and not services.intersection({SERVICE_FTMS, TACX_FEC_SERVICE})
        await self.async_set_unique_id(key)
        self._abort_if_unique_id_configured()
        headwind = (dev.name or "").upper().startswith(("HEADWIND", "KICKR HEADWIND"))
        return self.async_create_entry(title=self._found_name, data={
            "address": key, "profile": "wahoo_headwind" if headwind else "ble_hrs" if self._found_hrs else "auto",
            "machine": "headwind" if headwind else "heart_rate_monitor" if self._found_hrs else "auto",
            **{f"max_{k}": v for k, v in CAP_DEFAULTS.items()}})

    async def async_step_user(self, user_input=None):
        return self.async_show_menu(step_id="user", menu_options=["discover", "ble", "ant", "ant_trainer"])

    async def async_step_discover(self, user_input=None):
        if user_input is None:
            return self.async_show_form(step_id="discover", data_schema=vol.Schema({}))
        samples, error = await discover(self.hass)
        configured = {entry.unique_id for entry in self._async_current_entries()}
        self._ant_choices = available_devices(samples, configured)
        if error or not self._ant_choices:
            return self.async_show_form(step_id="discover", data_schema=vol.Schema({}),
                                        errors={"base": error or "ant_no_devices"})
        return await self.async_step_ant_pick()

    async def async_step_ant_pick(self, user_input=None):
        if user_input is not None:
            key = user_input["device"]
            if key not in self._ant_choices:
                return self.async_abort(reason="ant_no_devices")
            profile, device, trans = key.split(":")
            self._ant_selected = (int(device), int(trans))
            return await (self.async_step_ant() if profile == "ant_hrm" else self.async_step_ant_trainer())
        return self.async_show_form(step_id="ant_pick", data_schema=vol.Schema({
            vol.Required("device"): vol.In(self._ant_choices)}))

    async def async_step_ant(self, user_input=None):
        if user_input is not None:
            device = int(user_input["ant_device_id"])
            trans = int(user_input["ant_transmission_type"])
            await self.async_set_unique_id(f"ant_hrm:{device}:{trans}")
            self._abort_if_unique_id_configured()
            return self.async_create_entry(title=user_input["name"].strip() or f"ANT+ HRM {device}", data={
                "profile": "ant_hrm", "machine": "heart_rate_monitor",
                "ant_device_id": device, "ant_transmission_type": trans})
        return self.async_show_form(step_id="ant", data_schema=vol.Schema({
            vol.Required("ant_device_id", **({"default": self._ant_selected[0]} if hasattr(self, "_ant_selected") else {})): vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
            vol.Required("ant_transmission_type", default=getattr(self, "_ant_selected", (0, 1))[1]): vol.All(vol.Coerce(int), vol.Range(min=1, max=255)),
            vol.Required("name", default=f"ANT+ HRM {self._ant_selected[0]}" if hasattr(self, "_ant_selected") else "ANT+ HRM"): str}))

    async def async_step_ant_trainer(self, user_input=None):
        if user_input is not None:
            device = int(user_input["ant_device_id"])
            trans = int(user_input["ant_transmission_type"])
            await self.async_set_unique_id(f"ant_fec:{device}:{trans}")
            self._abort_if_unique_id_configured()
            return self.async_create_entry(title=user_input["name"].strip() or f"ANT+ FE-C {device}",
                data={**user_input, "profile": "ant_fec", "machine": "bike"})
        return self.async_show_form(step_id="ant_trainer", data_schema=vol.Schema({
            vol.Required("ant_device_id", **({"default": self._ant_selected[0]} if hasattr(self, "_ant_selected") else {})): vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
            vol.Required("ant_transmission_type", default=getattr(self, "_ant_selected", (0, 5))[1]): vol.All(vol.Coerce(int), vol.Range(min=1, max=255)),
            vol.Required("name", default=f"ANT+ FE-C {self._ant_selected[0]}" if hasattr(self, "_ant_selected") else "ANT+ trainer"): str,
            vol.Required("max_power", default=200): vol.All(vol.Coerce(float), vol.Range(min=0, max=4000)),
            vol.Required("max_resistance", default=10): vol.All(vol.Coerce(float), vol.Range(min=0, max=100)),
        }))

    async def async_step_ble(self, user_input=None):
        configured = {entry.unique_id for entry in self._async_current_entries()}
        devices = {
            dev.address: f"{dev.name or 'FTMS'} ({dev.address})"
            for dev in bluetooth.async_discovered_service_info(self.hass, connectable=True)
            if dev.address and dev.address not in configured
        }
        if not devices:
            return self.async_show_form(step_id="ble", errors={"base": "no_devices"})
        if user_input is not None:
            address = user_input["address"]
            await self.async_set_unique_id(address)
            self._abort_if_unique_id_configured()
            data = dict(user_input)
            name = devices.get(address, "")
            if (data.get("profile") == "auto" and
                    name.upper().startswith(("HEADWIND", "KICKR HEADWIND"))):
                data["profile"] = "wahoo_headwind"
                data["machine"] = "headwind"
            if data.get("profile") == "wahoo_headwind":
                data["machine"] = "headwind"
            if data.get("profile") == "ble_hrs" or data.get("machine") == "heart_rate_monitor":
                data.update(profile="ble_hrs", machine="heart_rate_monitor")
            return self.async_create_entry(title=name or address, data=data)
        form = {
            vol.Required("address"): vol.In(devices),
            vol.Required("profile", default="auto"): vol.In(PROFILE_OPTIONS),
            vol.Required("machine", default="auto"): vol.In(MACHINE_OPTIONS),
        }
        for kind, default in CAP_DEFAULTS.items():
            form[vol.Required(f"max_{kind}", default=default)] = vol.Coerce(float)
        return self.async_show_form(step_id="ble", data_schema=vol.Schema(form))
