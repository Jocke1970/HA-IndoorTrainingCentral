## 2026.12.0b6 – UI & UX Polish

- Green ITC power indicator while enabled; green enable and red disable buttons.
- Compact selected-equipment summary after connection request, with connection feedback and protocol labels.
- Connected devices use bold theme-aware text and connection icons; disconnected devices are grey.
- Icon-based BLE and ANT+ discovery buttons and explicit Start training session action.
- Existing ITC logo in preparation and activity headers.
- Unified persisted workout history across equipment, including disabled devices; activity icons, filters, details, rename and FIT download.
- Fixed active dashboard header rendering and preserved UI state during status polling.
- Expanded UI smoke tests to exercise preparation and active dashboard render paths.

### Beta limitations

Live Home Assistant UI testing and real equipment verification are still required. This release focuses on UI and archive access, not new machine-control functionality or virtual broadcast. History covers persisted summary files, not unrecovered raw-only journals. The main branch is unchanged.
