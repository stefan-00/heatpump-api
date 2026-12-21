## 1. Fixtures and probe

- [x] 1.1 Make `research/probe_view_pages.py` refuse any argument that is not `vN.rsp` or `vinfo:<id>:<path>`, before logging in. Verify by passing a space-joined argument: it exits without contacting the device.
- [x] 1.2 Save the WEB-RC `heatp.1 status` page, captured live with the session id scrubbed, as `heatpump-api/tests/fixtures/hp1_status.html`. Verify it contains `opStatCode` and no real session id.

## 2. Models and parsers

- [x] 2.1 Add `warning` to `HeatPumpUnit`, parsed from v21 id 123 with `_lenient(..., parse_on_off)`. Verify with fixture tests: `false` from the capture, `true` for `on`, `null` for a garbage or missing value with the core fields intact.
- [x] 2.2 Add `bus_status`, `trouble_indication`, `op_status_code` and `trouble_status_code` (optional strings), and a parser for the status page that finds rows by label. Verify against the fixture: `no error`, `normal`, `04`, `00`; a page lacking a row gives `null` for that field only.
- [x] 2.3 Add the `hp1` title marker and a `status` page marker. Verify `page_matches` accepts the fixture's title and rejects the HC1/HC2 setpoints titles, and the HC markers reject the status title.

## 3. Client

- [x] 3.1 In `get_status`, after the view-page fetches and inside the same lock hold, walk `MCR-BMS → heat source → heat pump 1 → status` and fill the four fields. Verify with a client test that serves a stub menu tree: the fields are populated and the requests are the six view pages plus five `menue.rsp` GETs, with no `info.rsp`/`execset`.
- [x] 3.2 Verify the failure paths each give a 200 status with the four fields `null`: a wrong title, a missing menu label, a `SessionExpiredError`, and an `httpx.RequestError` during the walk.
- [x] 3.3 Verify serialisation: a status request started while a setpoint operation holds the device lock makes no device request until the lock is released.

## 4. Home Assistant

- [x] 4.1 Add `Heatpump Warning` (binary, `problem`) and the four text sensors to `homeassistant/packages/heatpump.yaml` with the existing null guards. Verify the templates render `unavailable`/`off`/`04` against nulled and populated responses. (Populated path confirmed live: `off`, `no error`, `normal`, `00`, `00`; HA later showed `sensor.heatpump_op_status_code` as `04`, so the leading zero is kept in HA's state. The null path uses the same `is not none` availability guard as the heater sensors and was not exercised live.)
- [x] 4.2 Deploy: bump the add-on version, update it in HA, insert the five entities into the live package without replacing the file, run `ha core check`, restart Core. Verify the entities show live values. (2026-12-21: add-on 0.1.16, inserted after a dry run on the ha-config snapshot, `ha core check` passed, REST reloaded from the UI instead of a Core restart.)
- [x] 4.3 Verify the five entities are written to InfluxDB (query `/api/ds/query` for their `entity_id`s). (First points 17:33:06 on 2026-12-21, in measurements named after the entity, e.g. `sensor.heatpump_op_status_code`, since they have no unit; codes are stored as numbers in `value`.)

## 5. Docs

- [x] 5.1 In `docs/hpm-ui-surface.md`: record id 123 as exposed; relabel id 88 as `trouble` (`6.6.2`); add the `heatp.1 status` page (menu `2.2.1.4`), how it is reached, its normal values and that the v21 path gaps are empty in `vinfo.rsp`. Note how to check from InfluxDB whether a value changes at a protective stop.
- [x] 5.2 Correct `ha-config/CLAUDE.md`'s HPM liveness check: `curl http://192.168.68.76/` allocates a session that is never released.
