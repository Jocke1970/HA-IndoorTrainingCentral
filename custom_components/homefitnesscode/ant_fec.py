"""ANT+ FE-C telemetry and bounded command page encoding."""
import math

FE_DEVICE_TYPE = 17


def extended_identity(packet):
    if len(packet) < 13 or not packet[8] & 0x80:
        return None
    device = int.from_bytes(packet[9:11], "little")
    if not device or packet[11] not in (17, 120):
        return None
    return (device, packet[11], packet[12])


def decode_fec(payload):
    if len(payload) != 8:
        return None
    page = payload[0]
    if page == 16:
        speed = int.from_bytes(payload[4:6], "little")
        return {"speed_kmh": None if speed == 65535 else round(speed * .0036, 2),
                "heart_rate_bpm": payload[6] if 0 < payload[6] < 255 else None,
                "session_status": {1: "asleep", 2: "ready", 3: "running", 4: "finished"}.get((payload[7] >> 4) & 7, "unknown")}
    if page == 25:
        power = int.from_bytes(payload[5:7], "little") & 0xfff
        return {"cadence_rpm": None if payload[2] == 255 else payload[2],
                "power_w": None if power == 4095 else power}
    if page == 17:
        return {"resistance_level": None if payload[6] == 255 else payload[6] / 2}
    if page == 54:
        return {"fec_capabilities": payload[7] & 7}
    if page == 71:
        return {"fec_command_page": payload[1], "fec_command_sequence": payload[2],
                "fec_command_status": payload[3]}
    return None


def encode_fec_target(kind, value):
    if not math.isfinite(value):
        raise ValueError("Non-finite FE-C target")
    p = bytearray([255] * 8)
    if kind == "power" and 0 <= value <= 4000:
        p[0] = 49
        p[6:8] = round(value * 4).to_bytes(2, "little")
    elif kind == "resistance" and 0 <= value <= 100:
        p[0] = 48
        p[7] = round(value * 2)
    elif kind == "incline" and -20 <= value <= 20:
        p[0] = 51
        p[5:7] = round((value + 200) * 100).to_bytes(2, "little")
        p[7] = 80  # rolling resistance 0.004
    else:
        raise ValueError("Unsupported or out-of-range FE-C target")
    return bytes(p)
