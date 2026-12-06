"""Central ITC session state. No radio writes or motor commands here."""
from copy import deepcopy
from uuid import uuid4

KEY = "homefitnesscode_session_manager"
ACTIVITIES = {
    "treadmill": ("walking", "running"),
    "bike": ("indoor_cycling", "virtual_cycling"),
    "rower": ("indoor_rowing",),
}
PREPARING = {"discovery", "preparation"}


class SessionManager:
    """One session per HA instance; synchronous transitions are atomic on the HA loop."""

    def __init__(self):
        self._listeners = set()
        self.revision = 0
        self.phase = "off"
        self.session_id = None
        self.selection = None
        self.activity = None
        self.error = None

    def subscribe(self, listener):
        self._listeners.add(listener)
        return lambda: self._listeners.discard(listener)

    def snapshot(self):
        return {"revision": self.revision, "phase": self.phase,
                "enabled": self.phase != "off", "session_id": self.session_id,
                "selection": deepcopy(self.selection), "activity": self.activity,
                "active": self.phase in ("active", "paused"),
                "broadcast_active": False, "error": self.error}

    def _expect(self, revision, allowed):
        if type(revision) is not int or revision != self.revision:
            raise ValueError("Session changed; refresh and retry")
        if self.phase not in allowed:
            raise ValueError(f"Action not allowed in {self.phase}")

    def _advance(self, phase):
        self.phase = phase
        self.revision += 1
        for listener in tuple(self._listeners):
            listener()
        return self.snapshot()

    def power_on(self, revision):
        self._expect(revision, {"off"})
        self.session_id = uuid4().hex
        self.selection = self.activity = self.error = None
        return self._advance("discovery")

    def prepare(self, revision, profile, devices):
        self._expect(revision, PREPARING | {"ready"})
        # Reuse the profile validator so disabled devices and incorrect roles
        # cannot enter a session through the WebSocket interface.
        from .session_profiles import normalize_profile
        selected = normalize_profile(profile, devices)
        machine = next(d for d in devices if d["entry_id"] == selected["machine"])
        self.selection = {**selected, "machine_type": machine["machine"],
                          "auto_hr_entries": [d["entry_id"] for d in devices if not d["disabled"] and d["machine"] == "heart_rate_monitor"] if selected["heart_rate"] == "auto" else [],
                          "profile_id": profile.get("id")}
        self.activity = None
        return self._advance("preparation")

    def ready(self, revision, activity, devices):
        self._expect(revision, {"preparation"})
        from .session_profiles import normalize_profile
        normalize_profile(self.selection, devices)
        machine = next(d for d in devices if d["entry_id"] == self.selection["machine"])
        if machine["machine"] != self.selection["machine_type"]:
            raise ValueError("Machine type changed; prepare again")
        if activity not in ACTIVITIES[machine["machine"]]:
            raise ValueError("Activity does not match selected machine")
        if not machine.get("connected"):
            raise ValueError("Selected machine is not connected")
        # Broadcast is deliberately not available until a transport exists.
        if self.selection["broadcast"]["enabled"]:
            raise ValueError("Virtual broadcast is not available in this version")
        self.activity = activity
        return self._advance("ready")

    def observe(self, machine_id, *, active, paused=False):
        """Only physical telemetry of the selected machine may start a pass."""
        if not self.selection or machine_id != self.selection["machine"]:
            return self.snapshot()
        if self.phase in {"ready", "active", "paused"} and active:
            phase = "paused" if paused else "active"
            if phase != self.phase:
                return self._advance(phase)
        return self.snapshot()

    def finish(self, revision):
        self._expect(revision, {"active", "paused", "ready"})
        self.error = None
        return self._advance("finalizing")

    def finalized(self, *, saved, error=None):
        if self.phase != "finalizing":
            raise ValueError("No finalization pending")
        if not saved:
            self.error = str(error or "Workout could not be saved")[:250]
            return self._advance("save_error")
        return self._off()

    def retry_save(self, revision):
        self._expect(revision, {"save_error"})
        self.error = None
        return self._advance("finalizing")

    def power_off(self, revision):
        self._expect(revision, {"discovery", "preparation", "ready"})
        return self._off()

    def _off(self):
        self.session_id = self.selection = self.activity = self.error = None
        return self._advance("off")

    def allows_connection(self, entry_id):
        """Discovery uses passive advertisements; only selected entries connect."""
        if self.phase not in {"preparation", "ready", "active", "paused"} or not self.selection:
            return False
        return entry_id in (self.selection["machine"], self.selection.get("heart_rate"),
                            self.selection.get("fan")) or entry_id in self.selection.get("auto_hr_entries", [])

    def allows_control(self, entry_id):
        return self.allows_connection(entry_id) and self.phase in {"ready", "active", "paused"}

    def allows_recording(self, machine_id):
        return bool(self.selection and self.selection["machine"] == machine_id
                    and self.phase in {"ready", "active", "paused"})

    def allows_configuration(self):
        return self.phase in {"off", "discovery", "preparation", "ready"}

def connection_allowed(hass, entry_id):
    manager = hass.data.get(KEY)
    return bool(manager and manager.allows_connection(entry_id))


def control_allowed(hass, entry_id):
    manager = hass.data.get(KEY)
    return bool(manager and manager.allows_control(entry_id))
