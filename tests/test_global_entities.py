"""Verify global switch power handling without a running Home Assistant."""
import ast
import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest

ROOT = Path(__file__).parents[1] / "custom_components" / "homefitnesscode"

class HomeAssistantError(Exception):
    pass

tree = ast.parse((ROOT / "global_entities.py").read_text())
tree.body = [n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "set_power"]

def fixture(phase="off", busy=False):
    manager = SimpleNamespace(phase=phase, revision=0)
    def advance(revision, target):
        assert revision == manager.revision
        manager.phase = target
        manager.revision += 1
    manager.power_on = lambda rev: advance(rev, "discovery")
    def off(rev):
        if manager.phase not in {"discovery","preparation","ready"}:
            raise ValueError("Action not allowed")
        advance(rev, "off")
    manager.power_off = off
    manager.snapshot = lambda: {"phase":manager.phase,"revision":manager.revision}
    hass = SimpleNamespace(data={"session":manager,"lock":asyncio.Lock()})
    sync = AsyncMock()
    env = {"KEY":"session","LOCK_KEY":"lock","training_busy":lambda _:busy,
           "sync_devices":sync,"HomeAssistantError":HomeAssistantError}
    exec(compile(tree, "global_entities.py", "exec"),env)
    return hass,manager,sync,env["set_power"]

@pytest.mark.asyncio
async def test_power_cycle():
    hass,manager,sync,set_power=fixture()
    assert (await set_power(hass,True))["phase"]=="discovery"
    assert (await set_power(hass,False))["phase"]=="off"
    assert sync.await_count==2

@pytest.mark.asyncio
async def test_duplicate_power_request_is_idempotent():
    hass,manager,sync,set_power=fixture()
    await asyncio.gather(set_power(hass,True),set_power(hass,True))
    assert manager.revision==1
    sync.assert_awaited_once()

@pytest.mark.asyncio
@pytest.mark.parametrize("phase",["active","paused","finalizing","save_error"])
async def test_cannot_discard_session(phase):
    hass,manager,sync,set_power=fixture(phase)
    with pytest.raises(HomeAssistantError):
        await set_power(hass,False)
    assert manager.phase==phase
    sync.assert_not_awaited()

@pytest.mark.asyncio
async def test_busy_workout_blocks_power_off():
    hass,manager,sync,set_power=fixture("ready",True)
    with pytest.raises(HomeAssistantError):
        await set_power(hass,False)
    assert manager.phase=="ready"
    sync.assert_not_awaited()
