"""HomeFitnessCode / FTMS for Home Assistant."""
from pathlib import Path
from homeassistant.core import HomeAssistant
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry

from .const import DOMAIN, PLATFORMS
from .coordinator import HFCState
from .headwind import HeadwindState
from .ant_state import AntHub, AntHeartRateState, HUB_KEY
from .ant_trainer import AntTrainerState
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from .ws_capture import async_register as register_protocol_capture
from .ws_workout import async_register as register_workout_api
from .ws_devices import async_register as register_device_api
from .ws_profiles import async_register as register_profile_api
from .ws_session import async_register as register_session_api
from .global_entities import async_register as register_global_entities
from .entity_catalog import inferred_machine, registered_metrics
from homeassistant.helpers import entity_registry as er
import logging

_LOGGER = logging.getLogger(__name__)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    await hass.http.async_register_static_paths([
        StaticPathConfig("/homefitnesscode/brand/icon.png",
                         str(Path(__file__).parent / "brand" / "icon.png"), False),
        StaticPathConfig("/homefitnesscode/homefitnesscode-card.js",
                         str(Path(__file__).parent / "www" / "homefitnesscode-card.js"), False),
        StaticPathConfig("/indoor-training-central/indoor-training-central-card.js",
                         str(Path(__file__).parent / "www" / "homefitnesscode-card.js"), False)
    ])
    register_protocol_capture(hass)
    register_workout_api(hass)
    register_device_api(hass)
    register_profile_api(hass)
    register_session_api(hass)
    from .ant_probe import register_ant_probe
    hub = hass.data.setdefault(HUB_KEY, AntHub(hass))
    async def stop_ant(_event):
        await hub.shutdown()
    hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, stop_ant)
    register_ant_probe(hass)
    await register_global_entities(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    # Upgrade the beta's old HEADWIND entry in place: same config entry ID,
    # address and device identity. No manual deletion or re-pairing required.
    hint = inferred_machine(dict(entry.data), entry.title)
    if hint == "headwind" and entry.data.get("profile") != "wahoo_headwind":
        hass.config_entries.async_update_entry(entry, data={
            **entry.data, "profile": "wahoo_headwind", "machine": "headwind",
        })
    if hint == "heart_rate_monitor" and entry.data.get("profile") not in ("ble_hrs", "ant_hrm"):
        hass.config_entries.async_update_entry(entry, data={
            **entry.data, "profile": "ble_hrs", "machine": "heart_rate_monitor",
        })
    state = (AntTrainerState(hass, entry, hass.data[HUB_KEY])
             if entry.data.get("profile") == "ant_fec" else AntHeartRateState(hass, entry, hass.data[HUB_KEY])
             if entry.data.get('profile') == 'ant_hrm' else HeadwindState(hass, entry)
             if entry.data.get('profile') == 'wahoo_headwind'
             else HFCState(hass, entry))
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = state
    if isinstance(state, (HFCState, AntTrainerState)):
        await state.workouts.async_prepare()
    if isinstance(state, HFCState):
        await state.async_prepare_maintenance()
    platforms = ['sensor', 'binary_sensor'] if isinstance(state, AntHeartRateState) else PLATFORMS
    try:
        if isinstance(state, (AntHeartRateState, AntTrainerState)):
            await state.hub.attach(state)
        await state.async_config_entry_first_refresh()
        await hass.config_entries.async_forward_entry_setups(entry, platforms)
    except Exception:
        if isinstance(state, (AntHeartRateState, AntTrainerState)):
            await state.shutdown()
            hass.data[DOMAIN].pop(entry.entry_id, None)
        raise

    def prune_old_registry_entries() -> None:
        kind = state.data.get("machine_type", "auto")
        if kind not in ("headwind", "bike", "rower", "treadmill", "auto", "heart_rate_monitor"):
            return  # Unknown BLE device gets a minimal diagnostic entity set.
        profile = entry.data.get("profile", "auto")
        if profile == "auto":
            transport = getattr(state, "transport", None)
            if getattr(transport, "tacx", None) is not None:
                profile = "tacx_fec"
            elif transport is not None and transport.connected and state.data.get("protocol") == "ftms":
                profile = "ftms"
        desired = registered_metrics(kind, profile)
        prefix = f"{entry.unique_id or entry.entry_id}_"
        registry = er.async_get(hass)
        for item in list(er.async_entries_for_config_entry(registry, entry.entry_id)):
            if item.unique_id.startswith(prefix) and item.unique_id[len(prefix):] not in desired:
                _LOGGER.info("Pruning obsolete HomeFitnessCode entity: %s", item.entity_id)
                registry.async_remove(item.entity_id)

    prune_old_registry_entries()
    entry.async_on_unload(state.async_add_listener(prune_old_registry_entries))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    platforms = ['sensor', 'binary_sensor'] if entry.data.get('profile') == 'ant_hrm' else PLATFORMS
    if not await hass.config_entries.async_unload_platforms(entry, platforms):
        return False
    state = hass.data[DOMAIN].pop(entry.entry_id)
    state.capture.stop("unload")
    await state.shutdown()
    return True
