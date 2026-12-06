"""HA-free tests of the central session state machine."""
import ast
from copy import deepcopy
from pathlib import Path
from uuid import uuid4

import pytest

ROOT = Path(__file__).parents[1] / "custom_components" / "homefitnesscode"
env = {"deepcopy": deepcopy, "uuid4": uuid4,
       "MACHINES": {"bike","rower","treadmill"},
       "BROADCAST_SERVICES": {"ftms","hrs","cps","csc"}}
for filename in ("session_profiles.py", "session_manager.py"):
    tree = ast.parse((ROOT / filename).read_text())
    for node in ast.walk(tree):
        if hasattr(node, "body") and isinstance(node.body, list):
            node.body = [n for n in node.body if not isinstance(n, (ast.Import, ast.ImportFrom))]
    exec(compile(ast.fix_missing_locations(tree), filename, "exec"), env)
SessionManager = env["SessionManager"]
DEVICES = [
    {"entry_id":"bike","machine":"bike","disabled":False,"connected":True},
    {"entry_id":"hr","machine":"heart_rate_monitor","disabled":False,"connected":True},
    {"entry_id":"fan","machine":"headwind","disabled":False,"connected":True},
    {"entry_id":"band","machine":"treadmill","disabled":False,"connected":True},
]
PROFILE = {"name":"Ride","machine":"bike","heart_rate":"hr","fan":"fan"}


def prepared():
    m = SessionManager()
    m.power_on(0)
    m.prepare(m.revision, PROFILE, DEVICES)
    return m


def test_connections_and_control():
    m = SessionManager()
    assert not m.allows_connection("bike")
    m.power_on(0)
    assert not m.allows_connection("bike")
    m.prepare(m.revision, PROFILE, DEVICES)
    assert all(m.allows_connection(k) for k in ("bike","hr","fan"))
    assert not m.allows_connection("band")
    assert not m.allows_control("bike")
    assert not m.allows_recording("bike")
    m.ready(m.revision,"indoor_cycling",DEVICES)
    assert m.allows_control("bike") and m.allows_recording("bike")
    assert not m.allows_recording("hr")
    m.observe("bike",active=True)
    m.finish(m.revision)
    assert not m.allows_connection("bike")
    assert not m.allows_control("bike")
    m.finalized(saved=True)
    assert m.phase == "off"


def test_revisions_and_active_lock():
    m = prepared()
    with pytest.raises(ValueError):
        m.ready(m.revision-1,"indoor_cycling",DEVICES)
    m.ready(m.revision,"indoor_cycling",DEVICES)
    m.observe("band",active=True)
    assert m.phase == "ready"
    m.observe("bike",active=True)
    assert m.phase == "active"
    with pytest.raises(ValueError):
        m.power_off(m.revision)
    with pytest.raises(ValueError):
        m.prepare(m.revision,PROFILE,DEVICES)
    m.observe("bike",active=True,paused=True)
    assert m.phase == "paused"


def test_error_and_retry():
    m = prepared()
    m.ready(m.revision,"indoor_cycling",DEVICES)
    m.finish(m.revision)
    m.finalized(saved=False,error="disk error")
    assert m.phase == "save_error" and m.selection["machine"] == "bike"
    assert not m.allows_connection("bike")
    m.retry_save(m.revision)
    m.finalized(saved=True)
    assert m.phase == "off" and m.selection is None


def test_invalid_activity_and_disconnected_device():
    m = prepared()
    with pytest.raises(ValueError):
        m.ready(m.revision,"walking",DEVICES)
    with pytest.raises(ValueError):
        m.ready(m.revision,"indoor_cycling",[{**d,"connected":False} for d in DEVICES])
    assert m.phase == "preparation"


def test_broadcast_not_available():
    m = SessionManager()
    m.power_on(0)
    m.prepare(m.revision,{**PROFILE,"broadcast":{"enabled":True}},DEVICES)
    with pytest.raises(ValueError):
        m.ready(m.revision,"indoor_cycling",DEVICES)
    assert not m.snapshot()["broadcast_active"]


def test_snapshot_is_not_mutable_session():
    m = prepared()
    m.snapshot()["selection"]["machine"] = "band"
    assert m.selection["machine"] == "bike"
