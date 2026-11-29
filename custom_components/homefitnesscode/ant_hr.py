"""Read-only ANT+ HRM decoding, independent of USB and Home Assistant."""
from dataclasses import dataclass
import math

HR_DEVICE_TYPE = 120
MAX_GAP_SECONDS = 10


@dataclass
class HeartRateReceiver:
    """Track one ANT+ sensor; never synthesize missing beat intervals."""
    last_count: int | None = None
    last_ticks: int | None = None
    last_seen: float | None = None

    def decode(self, payload: bytes, now: float) -> dict | None:
        if len(payload) != 8 or not math.isfinite(now):
            return None
        page = payload[0] & 0x7f
        if page > 7:
            return None
        ticks = int.from_bytes(payload[4:6], "little")
        count, bpm = payload[6:8]
        if self.last_seen is not None and not 0 <= now-self.last_seen <= MAX_GAP_SECONDS:
            self.last_count = self.last_ticks = None
        values = {"heart_rate_bpm": bpm if 0 < bpm < 255 else None,
                  "rr_interval_ms": None, "beat_count": count}
        if self.last_count is not None:
            delta = (count-self.last_count) & 0xff
            if delta == 1 and self.last_ticks is not None:
                interval = ((ticks-self.last_ticks) & 0xffff)*1000/1024
                if 250 <= interval <= 3000 and values["heart_rate_bpm"] is not None:
                    values["rr_interval_ms"] = round(interval, 3)
        if count != self.last_count:
            self.last_count, self.last_ticks = count, ticks
        self.last_seen = now
        if page == 7 and payload[1] <= 100:
            values["battery_percent"] = payload[1]
        return values


def decode_extended_hr(packet: bytes):
    """Require the extended channel-ID flag and HRM device type."""
    if len(packet) < 13 or not packet[8] & 0x80 or packet[11] != HR_DEVICE_TYPE:
        return None
    device = int.from_bytes(packet[9:11], "little")
    if not device:
        return None
    return (device, packet[12]), packet[:8]
