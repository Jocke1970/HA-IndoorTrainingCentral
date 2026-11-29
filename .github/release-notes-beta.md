## 2026.12.0b1 — experimental ANT+ hardware probe

- Optional 60-second receive-only ANT+ HRM discovery using OpenANT 1.3.4.
- Developer Tools actions: homefitnesscode.ant_probe_start and homefitnesscode.ant_probe_stop.
- Inspect sensor.homefitnesscode_ant_probe and its devices attribute for device IDs, BPM, sample counts and last valid RR.
- No persistent ANT+ device entities, automatic HR source integration, FIT changes or ANT+ control yet.
- USB access from HA Core, ANT+ scanning and physical reception are not hardware-verified. Existing BLE workflows remain unchanged.
