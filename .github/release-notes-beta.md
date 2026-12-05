## 2026.12.0b4 – Device Manager and training profiles

- Card-based BLE/ANT+ discovery, registration, inventory, rename and enable/disable.
- Persistent machine preference and configurable control limits.
- Editable JSON-backed training profiles: create, edit, duplicate, delete, default and selected preference.
- Broadcast intent stored per profile, disabled by default; no actual advertising or external control.
- Administrator-only management APIs and guards against changes during detected training.
- 28 additional regression cases covering manager and profile logic.

### Limitations / practical testing

ANT+ discovery needs exclusive USB access; disable registered ANT+ entries before scanning. Profile selection opens the selected machine view only; HR/fan auto-application and session locking are not yet wired. Default profile is stored but not automatically applied. No import/export yet. New HA WebSocket and storage behavior still requires live HA verification; tests use mocked interfaces. Existing treadmill no-remote-start policy remains unchanged. Main remains untouched.
