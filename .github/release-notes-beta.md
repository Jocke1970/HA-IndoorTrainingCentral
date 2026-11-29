## 2026.12.0b2 — persistent ANT+ HRM

- Add ANT+ HRM through integration setup using device ID and transmission type from the hardware probe.
- Shared receive-only USB scanner; persistent HA heart rate, RR, battery (if reported), connection and protocol entities.
- ANT+ sources participate in automatic and preferred workout HR selection; existing journal and FIT export receive selected-source samples.
- Stale signals expire after 10 seconds, checked on a five-second coordinator interval.
- Probe disabled while persistent sensors own the receiver.
- b1 USB reception verified on Dynastream USB-m with TICKR. Persistent setup, reconnection and FIT export remain to be tested on hardware.
