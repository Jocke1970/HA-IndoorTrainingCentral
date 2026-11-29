"""FE-C packet and command regression tests."""
import importlib.util
import sys
from pathlib import Path
import pytest

spec = importlib.util.spec_from_file_location("itc_ant_fec", Path(__file__).parents[1] / "custom_components/homefitnesscode/ant_fec.py")
m = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = m
spec.loader.exec_module(m)

def test_general_and_power():
    assert m.decode_fec(bytes([16,25,0,0,0x10,0x27,73,0x30])) == {"speed_kmh":36.0,"heart_rate_bpm":73,"session_status":"running"}
    assert m.decode_fec(bytes([25,1,80,0,0,200,0,0])) == {"cadence_rpm":80,"power_w":200}
    assert m.decode_fec(bytes([25,1,255,0,0,255,15,0]))["power_w"] is None

def test_identity():
    assert m.extended_identity(bytes(8)+bytes([128,52,18,17,5])) == (0x1234,17,5)
    assert m.extended_identity(bytes(8)+bytes([0,52,18,17,5])) is None

def test_commands():
    assert m.encode_fec_target("power",150) == bytes([49,255,255,255,255,255,88,2])
    assert m.encode_fec_target("resistance",10) == bytes([48,255,255,255,255,255,255,20])
    for kind,value in [("power",-1),("power",4001),("resistance",101),("power",float("nan"))]:
        with pytest.raises(ValueError):
            m.encode_fec_target(kind,value)

def test_caps_and_status():
    assert m.decode_fec(bytes([54,0,0,0,0,0,0,7]))["fec_capabilities"] == 7
    assert m.decode_fec(bytes([71,49,2,3,0,0,0,0]))["fec_command_status"] == 3
