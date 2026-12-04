"""Discovery ownership and filtering regression tests without HA hardware."""
import ast
import asyncio
from pathlib import Path
from types import SimpleNamespace
import pytest

root = Path(__file__).parents[1] / "custom_components/homefitnesscode"
tree = ast.parse((root / "ant_discovery.py").read_text())
tree.body = [n for n in tree.body if not isinstance(n, (ast.Import, ast.ImportFrom))]
env = {"asyncio": asyncio, "DOMAIN": "homefitnesscode", "HUB_KEY": "hub"}
exec(compile(tree, "ant_discovery.py", "exec"), env)


def test_filter_and_identity():
    samples = {(123,120,1): {"heart_rate_bpm":73},
               (123,17,5): {"power_w":100}, (0,17,5): {},
               (1,18,1): {}, (3,17,0): {}}
    result = env["available_devices"](samples, {"ant_hrm:123:1"})
    assert result == {"ant_fec:123:5":"ANT+ FE-C · ID 123 / 5"}
    assert "73 bpm" in env["available_devices"](samples,set())["ant_hrm:123:1"]


@pytest.mark.asyncio
async def test_busy_does_not_open():
    hass = SimpleNamespace(data={"homefitnesscode_ant_probe_busy":True})
    assert await env["discover"](hass,0) == ({}, "ant_busy")
    assert hass.data["homefitnesscode_ant_probe_busy"]
    hass = SimpleNamespace(data={"hub":SimpleNamespace(members={1:1})})
    assert await env["discover"](hass,0) == ({}, "ant_busy")


class Receiver:
    def __init__(self, loop, callback):
        self.callback = callback
        self.alive = False
        self.thread = SimpleNamespace(is_alive=lambda:self.alive)
        self.status = "idle"

    def start(self):
        self.alive = True
        self.status = "receiving"
        self.callback((123,17,5),{"power_w":100})

    async def stop(self):
        self.alive = False
        self.status = "stopped"


@pytest.mark.asyncio
async def test_scan_releases_ownership(monkeypatch):
    monkeypatch.setitem(env,"AntReceiver",Receiver)
    hass = SimpleNamespace(data={})
    samples,error = await env["discover"](hass,0)
    assert error is None and (123,17,5) in samples
    assert not hass.data["homefitnesscode_ant_probe_busy"]


@pytest.mark.asyncio
async def test_stop_failure_keeps_ownership(monkeypatch):
    class Stuck(Receiver):
        async def stop(self):
            self.status = "error: stop failed"
    monkeypatch.setitem(env,"AntReceiver",Stuck)
    hass = SimpleNamespace(data={})
    assert await env["discover"](hass,0) == ({}, "ant_usb_error")
    assert hass.data["homefitnesscode_ant_probe_busy"]
