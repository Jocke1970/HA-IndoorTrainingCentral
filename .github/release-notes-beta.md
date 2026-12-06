## 2026.12.0b5 – Session Edition

- Central ITC master power, global status entities and a shared session state machine.
- Preparation workflow: select devices and heart-rate source, connect, choose activity, then show the activity dashboard.
- Session-selected BLE/ANT+ connections, local control permissions and equipment cleanup.
- Automatic heart-rate selection and locked source during recording.
- Generalized workout journals for treadmill, bike (BLE FTMS, Tacx BLE FE-C and ANT+ FE-C) and FTMS rower.
- FIT export v7 with activity-specific sport metadata, power and cadence; treadmill-only ACSM MET.
- Automatic ITC power-off after successful archive finalization; save-error retry; history accessible with ITC off.
- No remote treadmill start/resume. ITC power-off does not stop physical equipment.

### Beta limitations and practical validation

This is a substantial lifecycle change. Automated tests use isolated fixtures and Garmin SDK decoding, not a running Home Assistant installation or physical equipment. Verify integration startup, global switch registration, discovery, selected-device connection and disconnection, heart-rate routing, and real activity recording before relying on controls. ANT+ FE-C capabilities and radio command acknowledgement need hardware validation. Broadcast transport remains unavailable. Distance/time counters and rowing telemetry must be validated on actual devices. Incomplete recordings and disk-write failures may require manual recovery; do not assume every failed export is retryable. Main is unchanged.
