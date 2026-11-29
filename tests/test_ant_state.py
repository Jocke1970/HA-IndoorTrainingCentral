"""Exercise ANT+ coordinator methods without a HA runtime."""
import ast
import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import pytest

tree = ast.parse((Path(__file__).parents[1] / "custom_components/homefitnesscode/ant_state.py").read_text())
cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "AntHeartRateState")
cls.bases = []
cls.body = [n for n in cls.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in ("receive", "_async_update_data")]
env = {"asyncio": asyncio, "DOMAIN": "homefitnesscode"}
exec(compile(ast.fix_missing_locations(ast.Module(body=[cls], type_ignores=[])), "ant_state.py", "exec"), env)


@pytest.mark.asyncio
async def test_ant_hr_forwarding_and_timeout():
    state = env["AntHeartRateState"]()
    state.data = {"machine_type": "heart_rate_monitor"}
    state.entry = SimpleNamespace(entry_id="ant1")
    state.transport = SimpleNamespace(connected=False, _hr_at=0)
    journal = Mock()
    state.hass = SimpleNamespace(data={"homefitnesscode": {"treadmill": SimpleNamespace(data={"machine_type": "treadmill"}, workouts=journal)}})
    state.hub = SimpleNamespace(ensure_running=Mock())
    state.async_set_updated_data = lambda data: setattr(state, "data", data)
    state.receive({"heart_rate_bpm": 73, "rr_interval_ms": 821.289})
    assert state.data["connected"]
    journal.record_heart_rate.assert_called_once_with("ant1", 73, 821.289)
    state.transport._hr_at -= 11
    data = await state._async_update_data()
    assert not data["connected"]
    assert data["heart_rate_bpm"] is None
    assert data["rr_interval_ms"] is None
    state.receive({"heart_rate_bpm": None, "rr_interval_ms": None})
    assert not state.data["connected"]
    assert journal.record_heart_rate.call_count == 1
