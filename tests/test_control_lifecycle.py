"""Exercise actual coordinator methods with a minimal HA-free fixture."""
import ast
import asyncio
import logging
import math
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

source = Path(__file__).parents[1] / "custom_components/homefitnesscode/coordinator.py"
tree = ast.parse(source.read_text())
cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "HFCState")
names = {"_can_auto_arm", "lock_treadmill_control", "_auto_arm", "_sync_treadmill_control",
         "finish_workout", "select_hr_source", "workout_status"}
cls.bases = []
cls.body = [n for n in cls.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in names]
env = {"asyncio": asyncio, "math": math, "DOMAIN": "homefitnesscode", "_LOGGER": logging.getLogger(__name__)}
exec(compile(ast.fix_missing_locations(ast.Module(body=[cls], type_ignores=[])), str(source), "exec"), env)
State = env["HFCState"]


def fixture():
    state = State()
    state.transport = SimpleNamespace(machine_type="treadmill", connected=True, has_control=True,
                                      armed=False, _motion_at=asyncio.get_running_loop().time())
    async def arm():
        state.transport.armed = True
    state.transport.arm = AsyncMock(side_effect=arm)
    state.workouts = SimpleNamespace(active=True, paused=False, close=Mock(), hr_preference=None)
    state.data = {"session_status": "running"}
    state.targets = {"speed": 3}
    state._auto_arm_task = None
    state._auto_arm_attempted = False
    state.hass = SimpleNamespace(async_create_task=asyncio.create_task, data={"homefitnesscode": {}})
    state.async_set_updated_data = lambda data: setattr(state, "data", data)
    return state


@pytest.mark.asyncio
async def test_auto_arm_once_and_lock_on_pause():
    state = fixture()
    state._sync_treadmill_control()
    task = state._auto_arm_task
    await task
    assert state.transport.armed
    state._sync_treadmill_control()
    assert state.transport.arm.await_count == 1
    state.workouts.paused = True
    state._sync_treadmill_control()
    assert not state.transport.armed
    assert not state.targets
    state.workouts.paused = False
    state._sync_treadmill_control()
    await state._auto_arm_task
    assert state.transport.arm.await_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("reason", ["inactive", "stale", "disconnected", "safety_stop", "no_control"])
async def test_no_arm_without_safe_conditions(reason):
    state = fixture()
    if reason == "inactive":
        state.workouts.active = False
    elif reason == "stale":
        state.transport._motion_at -= 4
    elif reason == "disconnected":
        state.transport.connected = False
    elif reason == "safety_stop":
        state.data["session_status"] = "safety_stop"
    else:
        state.transport.has_control = False
    state._sync_treadmill_control()
    assert state._auto_arm_task is None
    state.transport.arm.assert_not_awaited()


@pytest.mark.asyncio
async def test_disconnect_during_control_request():
    state = fixture()
    entered = asyncio.Event()
    async def arm():
        entered.set()
        await asyncio.sleep(60)
    state.transport.arm = AsyncMock(side_effect=arm)
    state._sync_treadmill_control()
    task = state._auto_arm_task
    await entered.wait()
    state.transport.connected = False
    state._sync_treadmill_control()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not state.transport.armed


@pytest.mark.asyncio
async def test_finish_locks_immediately():
    state = fixture()
    state.transport.armed = True
    state.finish_workout()
    state.workouts.close.assert_called_once_with("manual")
    assert not state.transport.armed
    assert not state.data["armed"]


@pytest.mark.asyncio
async def test_hr_preference_fallback_and_session_lock():
    state = fixture()
    state.workouts.active = False
    now = asyncio.get_running_loop().time()
    def band(name, connected, age):
        b = State()
        b.data = {"machine_type": "heart_rate_monitor", "heart_rate_bpm": 90}
        b.transport = SimpleNamespace(connected=connected, _hr_at=now-age)
        b.entry = SimpleNamespace(title=name)
        return b
    state.hass.data["homefitnesscode"] = {
        "offline": band("HRM 600", False, 0), "m7": band("M7", True, 1),
        "stale": band("TICKR", True, 20)}
    state.workouts.hr_preference = "offline"
    state.select_hr_source()
    assert state.workouts.hr_source_id == "m7"
    state.workouts.active = True
    state.hass.data["homefitnesscode"]["m7"].transport.connected = False
    state.select_hr_source()
    assert state.workouts.hr_source_id == "m7"
    state.workouts.active = False
    state.select_hr_source()
    assert state.workouts.hr_source_id is None
