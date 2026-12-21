## Why

The Aquarea latched F25 on 2026-11-24 and 2026-12-16 after its 4th protective stop within 30 minutes. The stops have been happening since early November: the compressor ramps to 63–64 Hz under heating demand, runs 1–2 minutes and drops to 0 Hz. Nothing the API exposes changes at a stop, because `heat_pump.error_code` only changes once the fault latches. The heat pump's own warning flag and status codes are on pages the controller already serves; recording them gives the next stop a chance of carrying a code.

## What Changes

- `heat_pump.warning`: the Aquarea's `Stat-Warning` flag (v21.rsp id 123), as a boolean. It is on the page the status poll already fetches.
- `heat_pump.bus_status`, `trouble_indication`, `op_status_code` and `trouble_status_code`: `busStat`, `troubInd`, `opStatCode` and `trbStatCode` from the WEB-RC status page `MCR-BMS → heat source → heat pump 1 → status` (menu `2.2.1.4`). They are not on any view page, and `vinfo.rsp` does not serve them (the v21 parameter paths `6.6.8`/`.9`/`.12`/`.15`/`.18` are empty even with level-3 access). The codes are returned raw (`04`, `00`), the others as text.
- `trouble` is not added: it is already exposed as `heat_pump.operating_state` (v21 id 88, path `6.6.2`, labelled `trouble` on the status page), so a second field would duplicate it. The docs are corrected to call it `trouble`.
- The status poll navigates to that page on every call, inside the same `_device_lock` hold as the view-page fetches, and verifies the page title (`heatp.1 status`) before parsing. A failure of any kind leaves the four fields `null` and never fails the status request.
- `homeassistant/packages/heatpump.yaml` gains a `Heatpump Warning` binary sensor and four text sensors. Their names start with `Heatpump`, so ha-config's existing `sensor.heatpump_*` / `binary_sensor.heatpump_*` InfluxDB globs record them with no config change.
- `research/probe_view_pages.py` refuses malformed arguments before logging in (a malformed request wedged the controller's session pool on 2026-12-21).

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `heatpump-control`: the status includes the warning flag and the heat pump's status codes, the latter read from a navigated WEB-RC page.
- `ha-sensor-config`: the package exposes the new values as entities.

## Impact

- **Code**: `app/client.py` (status-page navigation in `get_status`), `app/parsers.py` (status-page parser, `hp1` title marker), `app/models.py` (five optional fields). Tests with fixtures captured from the live device.
- **API**: five new optional fields in `GET /api/v1/status`; nothing existing changes.
- **Device traffic**: five `menue.rsp` GETs per status poll, serialised with every other device request. No writes.
- **HA / InfluxDB**: five new entities, deployed into the live package by inserting them (the live file has diverged from this repo's copy and must not be overwritten).
- **Research**: `research/probe_hp1_status.py`, a read-only probe of the status page and of elevated `vinfo.rsp` reads, kept beside the other protocol probes.
- **Docs**: `docs/hpm-ui-surface.md` records the status page, its normal values and the `trouble` relabelling.
