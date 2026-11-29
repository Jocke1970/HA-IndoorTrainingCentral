"""ANT+ HRM decoding regression tests."""
import importlib.util
import sys
from pathlib import Path

spec = importlib.util.spec_from_file_location("itc_ant_hr", Path(__file__).parents[1] / "custom_components/homefitnesscode/ant_hr.py")
mod = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = mod
spec.loader.exec_module(mod)


def packet(ticks, count, bpm=80, page=0):
    return bytes([page, 0, 0, 0]) + ticks.to_bytes(2, "little") + bytes([count, bpm])


def test_rr_duplicate_and_rollover():
    r = mod.HeartRateReceiver()
    assert r.decode(packet(65000, 255), 1)["rr_interval_ms"] is None
    assert r.decode(packet(488, 0), 2)["rr_interval_ms"] == 1000
    assert r.decode(packet(488, 0), 2.2)["rr_interval_ms"] is None


def test_missing_beats_and_stale():
    r = mod.HeartRateReceiver()
    r.decode(packet(0, 1), 1)
    assert r.decode(packet(2048, 3), 3)["rr_interval_ms"] is None
    assert r.decode(packet(3072, 4), 20)["rr_interval_ms"] is None


def test_extended_identity():
    p = packet(100, 1) + bytes([128, 52, 18, 120, 1])
    assert mod.decode_extended_hr(p) == ((0x1234, 1), p[:8])
    assert mod.decode_extended_hr(p[:8]) is None
    assert mod.decode_extended_hr(p[:11] + bytes([17, 1])) is None


def test_invalid_and_battery():
    r = mod.HeartRateReceiver()
    assert r.decode(b"", 1) is None
    assert r.decode(packet(0, 0, 255), 1)["heart_rate_bpm"] is None
    assert r.decode(bytes([7, 85, 0, 0, 0, 0, 1, 80]), 2)["battery_percent"] == 85
