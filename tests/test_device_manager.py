"""Exercise manager actions without a running Home Assistant or radio."""
import ast
import asyncio
import math
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
import pytest

root = Path(__file__).parents[1] / "custom_components/homefitnesscode"
tree = ast.parse((root / "ws_devices.py").read_text())
tree.body = [n for n in tree.body if not isinstance(n, (ast.Import, ast.ImportFrom))]
for n in tree.body:
    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
        n.decorator_list = []
env = {"asyncio": asyncio, "math": math, "DOMAIN": "homefitnesscode",
       "CAP_DEFAULTS": {"speed":6,"incline":5,"power":200,"resistance":10},
       "websocket_api": SimpleNamespace(ERR_INVALID_FORMAT="invalid_format"),
       "ConfigEntryDisabler": SimpleNamespace(USER="user")}
exec(compile(tree, "ws_devices.py", "exec"), env)


def fixture(monkeypatch):
    entry = SimpleNamespace(entry_id="bike", domain="homefitnesscode", title="Trainer",
                            data={"machine":"bike"}, disabled_by=None, unique_id="123")
    other = SimpleNamespace(entry_id="foreign", domain="other", disabled_by=None)
    entries = {"bike":entry, "foreign":other}
    def update(e, **kwargs):
        for k,v in kwargs.items():
            setattr(e,k,v)
    async def disable(key,value):
        entries[key].disabled_by=value
    config = SimpleNamespace(async_get_entry=entries.get, async_entries=lambda domain:[entry],
                             async_update_entry=Mock(side_effect=update),
                             async_set_disabled_by=AsyncMock(side_effect=disable),
                             flow=SimpleNamespace(async_init=AsyncMock(return_value={"type":"create_entry"})))
    hass = SimpleNamespace(data={"homefitnesscode":{}}, config_entries=config)
    prefs = {}
    async def save(data):
        prefs.update(data)
    store = SimpleNamespace(async_save=AsyncMock(side_effect=save))
    async def preferences(hass):
        return store, dict(prefs)
    monkeypatch.setitem(env,"preferences",preferences)
    return hass,entry,prefs,SimpleNamespace(send_result=Mock(),send_error=Mock())


async def action(hass,conn,command,**kwargs):
    await env["ws_devices"](hass,conn,{"id":1,"action":command,**kwargs})


@pytest.mark.parametrize("value", [True, float("nan"),float("inf"),-1,4001,"100"])
def test_invalid_power(value):
    with pytest.raises(ValueError):
        env["validated_limits"]({"power":value})


def test_valid_limits():
    assert env["validated_limits"]({"power":200,"resistance":10}) == {"max_power":200.0,"max_resistance":10.0}
    with pytest.raises(ValueError):
        env["validated_limits"]({"unrecognized":1})


@pytest.mark.asyncio
async def test_selection_persist_and_disable(monkeypatch):
    h,e,p,c=fixture(monkeypatch)
    await action(h,c,"select",entry_id="bike")
    assert p["selected"]=="bike"
    await action(h,c,"list")
    assert c.send_result.call_args.args[1]["selected"]=="bike"
    await action(h,c,"enable",entry_id="bike",enabled=False)
    assert e.disabled_by=="user"
    assert c.send_result.call_args.args[1]["selected"] is None
    await action(h,c,"select",entry_id="bike")
    assert c.send_error.call_args.args[1]=="disabled"
    await action(h,c,"enable",entry_id="bike",enabled=True)
    assert e.disabled_by is None


@pytest.mark.asyncio
async def test_rename_and_limits_preserve_entry(monkeypatch):
    h,e,p,c=fixture(monkeypatch)
    await action(h,c,"rename",entry_id="bike",name=" My trainer ")
    await action(h,c,"limits",entry_id="bike",limits={"power":175})
    assert e.title=="My trainer"
    assert e.entry_id=="bike" and e.unique_id=="123"
    assert e.data=={"machine":"bike","max_power":175.0}


@pytest.mark.asyncio
@pytest.mark.parametrize("name",["rename","enable","select","limits","scan","add"])
async def test_busy_rejects_mutation(monkeypatch,name):
    h,e,p,c=fixture(monkeypatch)
    h.data["homefitnesscode"]["bike"]=SimpleNamespace(data={},workouts=SimpleNamespace(active=True))
    await action(h,c,name,entry_id="bike",name_unused="test")
    assert c.send_error.call_args.args[1]=="training_busy"
    h.config_entries.async_update_entry.assert_not_called()
    h.config_entries.async_set_disabled_by.assert_not_called()
    h.config_entries.flow.async_init.assert_not_called()


@pytest.mark.asyncio
async def test_registration_cache_and_flow(monkeypatch):
    h,e,p,c=fixture(monkeypatch)
    await action(h,c,"add",key="new")
    assert c.send_error.call_args.args[1]=="expired"
    h.data[env["CACHE"]]=(asyncio.get_running_loop().time(),{"new":{"name":"HRM","protocol":"ant"}})
    await action(h,c,"add",key="new")
    h.config_entries.flow.async_init.assert_awaited_once_with("homefitnesscode",context={"source":"itc_discovery"},data={"key":"new","name":"HRM"})
    assert c.send_result.call_args.args[1]["added"]=="new"


@pytest.mark.asyncio
async def test_foreign_entry_rejected(monkeypatch):
    h,e,p,c=fixture(monkeypatch)
    await action(h,c,"rename",entry_id="foreign")
    assert c.send_error.call_args.args[1]=="not_found"
