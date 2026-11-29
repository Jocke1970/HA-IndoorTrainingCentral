## 2026.12.0b2 — persistent ANT+ HRM and experimental FE-C trainer

- Shared ANT+ USB node with dedicated channels for HRM and FE-C.
- Passive discovery probe identifies HRM and FE-C device IDs and transmission types; run before adding permanent entries.
- Persistent ANT+ HRM entities, automatic/preferred HR source and treadmill journal integration.
- FE-C speed, cadence, power, heart rate, resistance, observed elapsed time and distance with rollover handling.
- Capability-gated ERG and basic resistance, explicit manual arm, channel-specific radio acknowledgment and fresh Page 71 command status confirmation.
- Disarm on signal loss, failed command or conflicting BLE trainer entry. Disable BLE trainer entry before ANT+ control; do not use other controlling apps concurrently.
- Simulated grade deliberately disabled pending user configuration. No automatic motor start or automatic trainer target commands.
- 86 Python tests and existing UI smoke tests passed on dev. USB scan was hardware verified in b1; dedicated channels, FE-C control, HA setup and FIT export still require hardware testing.
