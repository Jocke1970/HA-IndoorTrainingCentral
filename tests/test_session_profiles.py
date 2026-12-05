import ast
from pathlib import Path
from uuid import uuid4

import pytest

ROOT = Path(__file__).parents[1] / "custom_components" / "homefitnesscode"

def load_functions(filename, names, env):
    tree = ast.parse((ROOT / filename).read_text())
    tree.body = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
    exec(compile(tree, filename, "exec"), env)

ENV = {"MACHINES": {"bike", "rower", "treadmill"}, "BROADCAST_SERVICES": {"ftms", "hrs", "cps", "csc"}, "uuid4": uuid4}
load_functions("session_profiles.py", {"normalize_profile"}, ENV)
load_functions("ws_profiles.py", {"edit_profiles"}, ENV)
normalize = ENV["normalize_profile"]
edit = ENV["edit_profiles"]
DEVICES = [{"entry_id": k, "machine": v, "disabled": False} for k,v in [("bike", "bike"), ("band", "treadmill"), ("hr", "heart_rate_monitor"), ("fan", "headwind")]]
BASE = {"name":"Cycling", "machine":"bike", "heart_rate":"hr", "fan":"fan"}

def test_create_edit_duplicate_delete():
    data = edit({}, "create", {"profile": BASE}, DEVICES)
    original = data["profiles"][0]
    key = original["id"]
    assert original["broadcast"]["enabled"] is False
    data = edit(data, "update", {"profile_id":key,"profile":{**BASE,"heart_rate":"auto","fan":None}}, DEVICES)
    assert data["profiles"][0]["id"] == key
    assert data["profiles"][0]["heart_rate"] == "auto"
    assert data["profiles"][0]["fan"] is None
    data = edit(data, "duplicate", {"profile_id":key}, DEVICES)
    assert len(data["profiles"]) == 2
    assert data["profiles"][1]["id"] != key
    data = edit(data, "default", {"profile_id":key}, DEVICES)
    data = edit(data, "select", {"profile_id":key}, DEVICES)
    data = edit(data, "delete", {"profile_id":key}, DEVICES)
    assert data["default"] is None and data["selected"] is None
    assert len(data["profiles"]) == 1

@pytest.mark.parametrize("changes", [{"machine":"hr"},{"heart_rate":"bike"},{"fan":"hr"},{"name":""},{"broadcast":{"enabled":"yes"}},{"broadcast":{"services":["invalid"]}},{"machine":"band","broadcast":{"control":"external"}},{"machine":"band","broadcast":{"services":["ftms","cps"]}}])
def test_invalid_profile(changes):
    with pytest.raises(ValueError):
        normalize({**BASE,**changes}, DEVICES)

def test_disabled_and_missing_devices():
    data = edit({}, "create", {"profile":BASE}, DEVICES)
    key = data["profiles"][0]["id"]
    with pytest.raises(ValueError):
        edit(data,"select",{"profile_id":key}, [d for d in DEVICES if d["entry_id"]!="hr"])
    with pytest.raises(ValueError):
        normalize(BASE,[{**d,"disabled":d["entry_id"]=="bike"} for d in DEVICES])
    assert edit(data,"delete",{"profile_id":key},[])["profiles"] == []

def test_broadcast_preference():
    profile = normalize({**BASE,"broadcast":{"enabled":True,"services":["hrs","ftms","hrs"],"control":"external"}},DEVICES)
    assert profile["broadcast"] == {"enabled":True,"services":["ftms","hrs"],"control":"external"}
