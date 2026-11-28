## 2026.11.0b17 — automatic workout setup and compact UI

- Collapsible machine tiles; green connected state and distinct selected border; no default machine selection unless explicitly configured.
- Hide live metrics and controls for disconnected equipment; retain history and settings.
- Automatically select a connected heart-rate monitor with recent valid data, prefer a saved sensor if available, and lock the source identity during each workout.
- Display the actual selected heart-rate source.
- Automatically request treadmill FTMS control permission during an active workout with fresh physical movement; revoke on inactivity, safety stop, disconnect and manual session completion.
- No automatic motor start/resume, speed or incline commands. Bike and rower control remain manually armed.

70 Python tests passed on dev, including nine targeted coordinator regression cases; existing UI smoke tests passed. Real Q5/M7, mobile UI and Garmin Connect validation remain pending. Keep JSONL enabled during initial tests.
