"""Exercise FE-C command transactions with a deterministic fake radio."""
import ast
import asyncio
import logging
import math
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import pytest

root = Path(__file__).parents[1] / "custom_components/homefitnesscode"
env = {"asyncio": asyncio, "math": math, "time": time, "DOMAIN": "homefitnesscode",
       "CAP_DEFAULTS": {"power": 200, "resistance": 10}, "_LOGGER": logging.getLogger(__name__),
       "control_allowed": lambda hass, entry_id: hass.data.get("test_session_allowed", False),
       "BITS": {"resistance": 1, "power": 2},
       "REQUEST_STATUS": bytes([70,255,255,255,255,1,71,1]),
       "REQUEST_CAPABILITIES": bytes([70,255,255,255,255,1,54,1])}
exec(compile((root / "ant_fec.py").read_text(), "ant_fec.py", "exec"), env)
tree = ast.parse((root / "ant_trainer.py").read_text())
cls = next(n for n in tree.body if isinstance(n, ast.ClassDef))
cls.bases = []
cls.body = [n for n in cls.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name != "__init__"]
exec(compile(ast.fix_missing_locations(ast.Module(body=[cls], type_ignores=[])), "ant_trainer.py", "exec"), env)


def state_fixture(replies):
    s = env["AntTrainerState"]()
    s.entry = SimpleNamespace(entry_id="trainer", data={"max_power": 200, "max_resistance": 10})
    s.identity = (123,17,5)
    s.hass = SimpleNamespace(data={"homefitnesscode": {}, "test_session_allowed": True})
    s.capture = Mock()
    s.transport = SimpleNamespace(connected=True, armed=False, has_control=True)
    s.data = {"machine_type": "bike", "protocol": "ant_fec"}
    s.last_seen = time.monotonic()
    s.caps = 3
    s.targets = {}
    s.status = None
    s.status_generation = 0
    s.status_event = asyncio.Event()
    s.command_lock = asyncio.Lock()
    s.request_at = time.monotonic()
    s.async_set_updated_data = lambda data: setattr(s,"data",data)
    sent = []
    async def send(payload, guard):
        assert guard()
        sent.append(payload[0])
        if payload[0] == 70:
            reply = next(replies, None)
            if reply:
                s.receive(dict(zip(("fec_command_page","fec_command_sequence","fec_command_status"),reply)))
            else:
                raise TimeoutError("no response")
    s._send = send
    return s,sent


@pytest.mark.asyncio
async def test_success_and_stale_status():
    s,sent = state_fixture(iter([(49,255,0),(49,255,0),(49,0,4),(49,0,0)]))
    await s.command("arm")
    await s.set_target("power",150)
    assert s.targets == {"power":150}
    assert sent == [70,49,70,70,70]


@pytest.mark.asyncio
@pytest.mark.parametrize("reply", [(49,3,3),(49,3,2),None])
async def test_rejection_and_timeout(reply):
    s,sent = state_fixture(iter([(49,2,0),reply]))
    await s.command("arm")
    with pytest.raises((ValueError,TimeoutError)):
        await s.set_target("power",100)
    assert not s.transport.armed
    assert not s.targets


@pytest.mark.asyncio
async def test_limits_capabilities_and_exclusive():
    s,sent = state_fixture(iter([]))
    await s.command("arm")
    with pytest.raises(ValueError):
        await s.set_target("power",201)
    s.caps = 1
    with pytest.raises(PermissionError):
        await s.set_target("power",100)
    s.hass.data["homefitnesscode"]["ble"] = SimpleNamespace(data={"machine_type":"bike","protocol":"tacx_fec"})
    with pytest.raises(PermissionError):
        await s.command("arm")
    assert not sent


@pytest.mark.asyncio
async def test_gap_requires_rearm():
    s,sent = state_fixture(iter([]))
    await s.command("arm")
    s.last_seen -= 6
    s.receive({"speed_kmh":10})
    assert s.transport.connected
    assert not s.transport.armed
    assert s.caps == 0
    assert not sent


def test_counter_rollover_and_gap():
    c = env["FecCounters"]()
    def page(t,d,status=0x34):
        return bytes([16,25,t,d,0,0,255,status])
    c.update(page(255,255),1)
    result = c.update(page(3,5),2)
    assert result["elapsed_s"] == 1
    assert result["distance_km"] == .006
    result = c.update(page(3,5),2.1)
    assert result["elapsed_s"] == 1
    assert result["distance_km"] == .006
    result = c.update(page(50,90),20)
    assert result["elapsed_s"] == 1
    c.update(page(0,0,0x24),21)
    assert c.update(page(1,1),22)["elapsed_s"] == 0

@pytest.mark.asyncio
async def test_session_revocation_blocks_targets():
    s,sent = state_fixture(iter([]))
    await s.command("arm")
    s.hass.data["test_session_allowed"] = False
    with pytest.raises(PermissionError):
        await s.set_target("power",100)
    assert not s.transport.armed
    with pytest.raises(PermissionError):
        await s.command("arm")
    assert not sent
