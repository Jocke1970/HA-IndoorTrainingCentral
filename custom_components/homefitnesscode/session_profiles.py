"""Stored preparation preferences only; never grant control or start equipment."""

from .const import DOMAIN

MACHINES = {"bike", "rower", "treadmill"}
BROADCAST_SERVICES = {"ftms", "hrs", "cps", "csc"}


def normalize_profile(value, devices):
    """Validate device roles and broadcast intent against current inventory."""
    if not isinstance(value, dict):
        raise ValueError("Invalid training profile")
    name = value.get("name", "")
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 80:
        raise ValueError("Invalid profile name")
    if any(ord(c) < 32 for c in name):
        raise ValueError("Invalid profile name")
    by_id = {d["entry_id"]: d for d in devices if not d["disabled"]}
    machine = value.get("machine")
    if not isinstance(machine, str) or by_id.get(machine, {}).get("machine") not in MACHINES:
        raise ValueError("Select an enabled training machine")
    hr = value.get("heart_rate", "auto")
    if not isinstance(hr, str) or (hr not in ("auto", "none") and
            by_id.get(hr, {}).get("machine") != "heart_rate_monitor"):
        raise ValueError("Invalid heart rate source")
    fan = value.get("fan")
    if fan is not None and (not isinstance(fan, str) or by_id.get(fan, {}).get("machine") != "headwind"):
        raise ValueError("Invalid fan")
    broadcast = value.get("broadcast", {})
    if not isinstance(broadcast, dict) or type(broadcast.get("enabled", False)) is not bool:
        raise ValueError("Invalid broadcast preference")
    services = broadcast.get("services", ["ftms"])
    if not isinstance(services, list) or not all(isinstance(s, str) and s in BROADCAST_SERVICES for s in services):
        raise ValueError("Invalid broadcast services")
    if "ftms" not in services:
        raise ValueError("FTMS is required for a virtual training machine")
    if by_id[machine]["machine"] != "bike" and any(s in ("cps", "csc") for s in services):
        raise ValueError("Cycling broadcast services require a bike")
    mode = broadcast.get("control", "read_only")
    if mode not in ("read_only", "local", "external"):
        raise ValueError("Invalid broadcast control preference")
    if by_id[machine]["machine"] == "treadmill" and mode == "external":
        raise ValueError("External treadmill control is not supported")
    return {"schema": 1, "name": name.strip(), "machine": machine,
            "heart_rate": hr, "fan": fan,
            "broadcast": {"enabled": broadcast.get("enabled", False),
                          "services": sorted(set(services)), "control": mode}}
