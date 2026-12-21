# Heatpump Control

## Purpose

Retrieves the current heatpump state by parsing HTML view pages from the HPM web UI and returns it as a structured multi-subsystem data model.
## Requirements
### Requirement: Read current heatpump state
The service SHALL retrieve the current state of the HPM heating system by fetching the HTML view pages for the heat pump unit, heating circuit 1, and domestic hot water subsystem, and return it as a structured `SystemStatus` model. The model SHALL include the system operating mode, outdoor temperature, heat pump unit status, heating circuit 1 status, and domestic hot water status.

#### Scenario: State retrieval succeeds
- **WHEN** a status request is made and all three view pages respond successfully
- **THEN** the service returns a `SystemStatus` object with all fields populated, including: operating mode (one of off/auto/summer/vacation/nominalOp/manual), heat pump on/off state, outlet and return water temperatures, compressor frequency, heating circuit flow setpoint and actual temperature, room setpoint, DHW target and actual tank temperature, and outdoor temperature

#### Scenario: Web UI returns unexpected response structure
- **WHEN** a view page response does not contain the expected parameter anchors (e.g. after a firmware update)
- **THEN** the service SHALL return a 502 error with a message indicating the upstream response was unparseable, and log the raw HTML for diagnostics

#### Scenario: One subsystem page is unreachable
- **WHEN** one of the view page requests fails with a network error while others succeed
- **THEN** the service SHALL return a 502 error and SHALL NOT return a partial status object

### Requirement: System data model reflects HPM structure
The service SHALL model the heatpump state as a multi-subsystem structure, not as a flat air-conditioner model. The `SystemStatus` type SHALL contain nested models for the heat pump unit, heating circuit, and domestic hot water.

#### Scenario: Status response matches HPM subsystem structure
- **WHEN** `GET /api/v1/status` is called
- **THEN** the JSON response contains top-level fields `operating_mode`, `outdoor_temp`, `heat_pump`, `heating_circuit_1`, and `domestic_hot_water`, each with the sub-fields defined in the data model

#### Scenario: Old AC-style fields are absent
- **WHEN** `GET /api/v1/status` is called
- **THEN** the response SHALL NOT contain fields named `mode`, `fan_speed`, `current_temp`, or `target_temp` (the prior air-conditioner model fields)

### Requirement: Read and write the HC2 flow-temperature limitation

The service SHALL read and write the HC2 "setpoint limitation" function on the HPM WEB-RC interface. It SHALL navigate to the limitation page by matching menu link labels from root — `MCR-BMS → heatCirc. → heatC. 2 → function → setpoint limitation` — never by hard-coded `(branchnr, level)` pairs, and SHALL serialise this navigation with all other device requests under a single lock so concurrent operations on the stateful session do not interfere.

Label matching alone is insufficient to establish the target, because HC1 exposes an identically labelled `function → setpoint limitation` path and both circuits' limitation pages occupy the same `(bn=2, lv=5)` coordinates. Before reading values from or writing values to the limitation page, the service SHALL confirm the page identifies as the HC2 limitation page, and SHALL re-confirm that identity immediately before the first write. A write SHALL NOT be issued against an unverified page. Detecting the page by the presence of `active`/`minFl`/`maxFl` fields alone SHALL NOT be treated as verification, because HC1's limitation page carries the same fields.

For reads, the service SHALL parse the `active`, `minFl`, and `maxFl` values (device params `2.5.2.3.6.1`/`.2`/`.3`) from the verified limitation page HTML. If the page's expected values cannot be parsed, the service SHALL surface an error and SHALL NOT substitute defaults for the missing values in any subsequent write decision.

For writes, the service SHALL set each target parameter via `POST /execset.rsp` using the limitation page's branch/level (position within the page: `active`, `minFl`, `maxFl`). It SHALL support writing `active` (enable or disable) independently, without requiring a `minFl`/`maxFl` write. Writes whose requested value already matches the device's current value SHALL be skipped. When a flow floor is being written, the service SHALL pre-validate it against the range reported by `info.rsp` for that parameter and against the device constraint `maxFl > minFl` before writing, and SHALL write `maxFl` before `minFl` so the floor never transiently exceeds the cap. Every parameter written — `active` and `maxFl` as well as `minFl` — SHALL be range-validated before it is written. Because the device returns a 302 redirect for both success and failure, the service SHALL rely on this pre-validation rather than the response status to reject invalid writes, and SHALL additionally read the page back after writing to confirm all written parameters hold their requested values.

#### Scenario: Read the current limitation
- **WHEN** the service reads the HC2 flow limitation
- **THEN** it navigates by label to the setpoint-limitation page, confirms the page identifies as the HC2 limitation page, and returns the parsed `active`, `minFl`, and `maxFl` values

#### Scenario: Write the limitation with set-and-enable
- **WHEN** the service applies a flow-floor change for HC2 without an explicit enabled state
- **THEN** it confirms the page identity, re-confirms it immediately before writing, then writes `maxFl` (strictly greater than the floor), then `minFl`, then `active = 1` via `execset`, skipping any of those whose value already matches, after validating each value against its `info.rsp` range and the `maxFl > minFl` constraint, and finally reads back to confirm

#### Scenario: Toggle the enabled state only
- **WHEN** the service is asked to enable or disable the limitation without a new floor
- **THEN** it confirms the page identity and writes only the `active` parameter (`1` or `0`) via `execset`, does not write `minFl`/`maxFl`, and reads back to confirm `active`

#### Scenario: Write target cannot be verified
- **WHEN** the page reached for a limitation write does not identify as the HC2 limitation page, either after navigation or on re-confirmation immediately before writing
- **THEN** the service SHALL NOT issue any `execset` request and SHALL surface a 502

#### Scenario: Current values cannot be parsed before a write
- **WHEN** the limitation page's `active`/`minFl`/`maxFl` values cannot be parsed
- **THEN** the service SHALL surface an error and SHALL NOT proceed to write using default or assumed current values

#### Scenario: Pre-validation rejects an invalid write
- **WHEN** a requested limitation value is outside the device's `info.rsp` range, or would make `maxFl <= minFl`
- **THEN** the service SHALL NOT issue the `execset` request and SHALL surface a validation error

#### Scenario: Write does not take effect
- **WHEN** the read-back after a limitation write shows a value other than the one requested
- **THEN** the service SHALL surface a 502 rather than reporting success

### Requirement: Skip device writes that would not change a value

Before issuing any `execset`, the service SHALL compare the requested value with the value currently shown on the verified page, and SHALL skip the write when they are equal within the same tolerance used for read-back confirmation. Skipping SHALL be logged.

A write whose requested value already equals the value the device reports **cannot be verified**: the
read-back afterwards passes whether the write landed on the intended parameter, on a different
parameter, or nowhere at all. Such writes therefore carry risk with no benefit.

An operation in which every requested value is already satisfied SHALL issue no `execset` at all and
SHALL still return success with the current confirmed state, so callers cannot distinguish a skipped
no-op from an applied write.

Consequently every `execset` the service does issue changes the page, which is what makes read-back
confirmation a real check rather than a tautology.

#### Scenario: Flow floor already at the requested value
- **WHEN** a flow-limit write requests `minFl = 34.0` and the verified limitation page already shows `minFl = 34.0`, with the limitation already enabled
- **THEN** the service SHALL issue no `execset` requests and SHALL return 200 with the current state

#### Scenario: Floor matches but the limitation is disabled
- **WHEN** a flow-limit write requests a floor that already matches, but `active` is currently `0` and the request implies enabling
- **THEN** the service SHALL skip the `minFl` and `maxFl` writes and SHALL still write `active`

#### Scenario: Value differs, so the write is issued and verifiable
- **WHEN** a flow-limit write requests a floor different from the current value
- **THEN** the service SHALL issue the write, and the read-back afterwards SHALL prove it landed by showing the new value

### Requirement: Status includes heat-source demand, buffer and mixing-valve values
The status returned by `GET /api/v1/status` SHALL also include the following values, all read from the HPM view pages without WEB-RC navigation.

- **Heat pump unit (`v21.rsp`):**
  - `hc_setpoint` (id 109): the heating setpoint the controller sends to the heat pump, in °C;
  - `operating_state` (id 88) and `heat_demand` (id 89): as the text the device shows;
  - `defrost` (id 124): a boolean.
- **A new `buffer` subsystem (`v100100.rsp`):**
  - `temp` (id 61): the buffer tank temperature, in °C;
  - `setpoint` (id 59): the zone-1 buffer setpoint, in °C.
- **Mixing-valve position (`Y-contr.`), in percent:**
  - HC1: `heating_circuit_1.valve_position` (id 16 on `v30.rsp`);
  - HC2: `heating_circuit_2.valve_position` (id 30 on `v3.rsp`).

Each value SHALL be reported as the device shows it, without substitution. A setpoint the controller reports while there is no demand is returned as-is, not replaced or suppressed.

These values are additive: existing status fields SHALL keep their names, types and meaning.

A value that is missing or can't be parsed SHALL be returned as `null`, and SHALL NOT fail the status request. If the buffer page can't be parsed, `buffer` SHALL be `null`. Failing to reach the buffer page SHALL be handled like failing to reach any other view page.

#### Scenario: All new values present
- **WHEN** `GET /api/v1/status` is called and every view page, including the buffer page, responds with the expected parameters
- **THEN** the response contains `heat_pump.hc_setpoint`, `heat_pump.operating_state`, `heat_pump.heat_demand`, `heat_pump.defrost`, `buffer.temp`, `buffer.setpoint`, `heating_circuit_1.valve_position` and `heating_circuit_2.valve_position`, each populated from the device

#### Scenario: Buffer temperature shown without a unit
- **WHEN** the buffer page shows the buffer temperature as a bare number with no `°C` suffix (e.g. `42.5`)
- **THEN** `buffer.temp` is that number, parsed as a float

#### Scenario: One new value is missing
- **WHEN** a view page lacks one of the new parameters, e.g. after a firmware update, while all existing parameters are present
- **THEN** the response is HTTP 200, the missing value is `null`, and every other field is populated as before

#### Scenario: Buffer page unparseable
- **WHEN** the buffer page responds but contains none of the expected buffer parameters
- **THEN** the response is HTTP 200 with `buffer` set to `null`, and the service logs a warning

#### Scenario: Buffer page unreachable
- **WHEN** the buffer page request fails with a network error
- **THEN** the service returns a 502 error and does not return a partial status object, as for any other view page

#### Scenario: Existing fields unchanged
- **WHEN** `GET /api/v1/status` is called after this change
- **THEN** every field present before the change is still present, with the same name, type and value semantics

### Requirement: Status includes each heating circuit's operating period and active room setpoint
The status returned by `GET /api/v1/status` SHALL include, for each heating circuit, the operating period in force and the room setpoint for that period, read from the view pages the status already fetches and without WEB-RC navigation.

For `heating_circuit_1` (`v30.rsp`) and `heating_circuit_2` (`v3.rsp`):

- `operating_status`: the operating-mode string as the device shows it, whitespace-collapsed (HC1 id 6, HC2 id 20), e.g. `nom. oper. OT1`;
- `timer_status`: the timer string as the device shows it, whitespace-collapsed (HC1 id 8, HC2 id 22), e.g. `timer-OT1 ----------`;
- `period`: the period in force, derived from `operating_status`, as one of `OT1`, `OT2`, `OT3`, `OT4`, `NO`, `SNOT`;
- `active_room_setpoint`: the room setpoint for `period`, in °C, taken from the same view page: `OT1` → `room_ot1`, `OT2` → `room_ot2`, `NO` → `room_setpoint` (roomNO).

`period` SHALL be derived from the operating status rather than the timer status, because the operating status also reflects the system mode switch (e.g. holiday forces the NO setpoints regardless of the timer). An operating status whose final token is not one of the listed periods SHALL give `period = null`; the service SHALL NOT infer a period from partial matches.

`active_room_setpoint` SHALL be `null` when `period` is `null`, when `period` is `OT3`, `OT4` or `SNOT` (whose setpoints are not on the view page), or when the matching view-page value is missing. The service SHALL NOT perform WEB-RC navigation to resolve it.

All four fields are additive and best-effort. A missing or unrecognised value SHALL be `null` and SHALL NOT fail the status request or change any other field.

`room_setpoint` keeps its value and meaning: it is the non-occupation-time setpoint `roomNO`, not a nominal or default setpoint.

#### Scenario: Circuit in occupation time 1
- **WHEN** HC1's operating status reads `nom. oper. OT1` and its view page shows `roomOT1 18.0 °C`
- **THEN** `heating_circuit_1.period` is `OT1`, `active_room_setpoint` is `18.0`, and `operating_status` / `timer_status` carry the device strings

#### Scenario: Circuit in occupation time 2
- **WHEN** HC2's operating status reads `nom. oper. OT2` and its view page shows `roomOT2 27.0 °C`
- **THEN** `heating_circuit_2.period` is `OT2` and `active_room_setpoint` is `27.0`

#### Scenario: Circuit in special non-occupation time
- **WHEN** HC2's operating status reads `red. oper. SNOT` and its timer status reads `timer-SNOT ----`
- **THEN** `heating_circuit_2.period` is `SNOT`, `active_room_setpoint` is `null`, and the raw strings are returned as shown

#### Scenario: Unrecognised operating status
- **WHEN** a circuit's operating status is a string whose final token is not a known period (e.g. a frost-protection or off state)
- **THEN** `period` and `active_room_setpoint` are `null`, `operating_status` carries the raw string, and the response is HTTP 200 with every other field populated as before

#### Scenario: Operating status absent
- **WHEN** a circuit's view page lacks the operating-status or timer parameter
- **THEN** the corresponding fields are `null` and the rest of the status is unaffected

#### Scenario: No extra device traffic
- **WHEN** `GET /api/v1/status` is called
- **THEN** the service fetches the same view pages as before this change and issues no `menue.rsp`, `info.rsp` or `execset.rsp` request

### Requirement: Status includes tank-heating, heater and DHW-setpoint values
The status returned by `GET /api/v1/status` SHALL also include the following values in `heat_pump`, read from the heat pump unit view page (`v21.rsp`) without WEB-RC navigation and without any additional request to the device:

- `tank_heating` (id 117, `OP-TANK`): a boolean, whether the heat pump is in tank (DHW) mode;
- `electric_heater` (id 120, `Stat-Heater`): a boolean, the backup electric heater's status;
- `booster_heater` (id 121, `Stat-Booster`): a boolean, the tank booster heater's status;
- `dhw_setpoint` (id 110, `setp.DHW`): the DHW setpoint the controller sends to the heat pump, in °C.

The booleans SHALL be `true` when the device shows `on` and `false` when it shows `off`; any other text is unparseable.

`dhw_setpoint` SHALL be reported as the device shows it. A setpoint the controller reports while there is no demand (a low placeholder such as `2 °C`) is returned as-is, not replaced or suppressed. It is distinct from `domestic_hot_water.setpoint`, which is the controller's own tank setpoint, and neither SHALL be derived from the other.

These values are additive: existing status fields SHALL keep their names, types and meaning.

A value that is missing or can't be parsed SHALL be returned as `null`, and SHALL NOT fail the status request.

#### Scenario: All four values present
- **WHEN** `GET /api/v1/status` is called and `v21.rsp` shows `OP-TANK off`, `Stat-Heater off`, `Stat-Booster off` and `setp.DHW 2 °C`
- **THEN** the response contains `heat_pump.tank_heating = false`, `heat_pump.electric_heater = false`, `heat_pump.booster_heater = false` and `heat_pump.dhw_setpoint = 2.0`

#### Scenario: A heater reads on
- **WHEN** `v21.rsp` shows `Stat-Booster on`
- **THEN** `heat_pump.booster_heater` is `true`

#### Scenario: Values missing from the page
- **WHEN** `v21.rsp` lacks ids 110, 117, 120 and 121
- **THEN** all four fields are `null`, the request succeeds, and the existing `heat_pump` fields are populated as before

#### Scenario: Unparseable value
- **WHEN** `v21.rsp` shows a value for one of the four ids that is neither `on`/`off` (for the booleans) nor a number (for `dhw_setpoint`)
- **THEN** that field is `null` and the request still succeeds

### Requirement: Status includes the heat pump's warning flag
The status returned by `GET /api/v1/status` SHALL include `heat_pump.warning`, the Aquarea's `Stat-Warning` flag (v21.rsp id 123), read from the heat pump unit view page without any additional request to the device.

It SHALL be `true` when the device shows `on` and `false` when it shows `off`. A value that is missing or is neither SHALL be returned as `null` and SHALL NOT fail the status request. Existing status fields SHALL keep their names, types and meaning.

#### Scenario: Warning off
- **WHEN** `v21.rsp` shows `Stat-Warning off`
- **THEN** `heat_pump.warning` is `false`

#### Scenario: Warning on
- **WHEN** `v21.rsp` shows `Stat-Warning on`
- **THEN** `heat_pump.warning` is `true`

#### Scenario: Warning missing or unparseable
- **WHEN** `v21.rsp` lacks id 123, or shows a value other than `on`/`off` for it
- **THEN** `heat_pump.warning` is `null`, the request succeeds and the other `heat_pump` fields are populated as before

### Requirement: Status includes the heat pump's status codes
The status returned by `GET /api/v1/status` SHALL include `bus_status` (`busStat`), `trouble_indication` (`troubInd`), `op_status_code` (`opStatCode`) and `trouble_status_code` (`trbStatCode`) in `heat_pump`, read from the heat pump's WEB-RC status page (`MCR-BMS → heat source → heat pump 1 → status`). The first two are text with whitespace collapsed; the codes are the raw string the device shows, leading zeros kept.

#### Scenario: Codes read from the status page
- **WHEN** the status page shows `busStat no error`, `troubInd normal`, `opStatCode 04` and `trbStatCode 00`
- **THEN** the response contains `bus_status = "no error"`, `trouble_indication = "normal"`, `op_status_code = "04"` and `trouble_status_code = "00"`

#### Scenario: A row is missing
- **WHEN** the status page has no `trbStatCode` row
- **THEN** `trouble_status_code` is `null` and the other three are reported

### Requirement: The status page is read only when verified and never between another operation's steps
The status page SHALL be read on every status request, serialised with every other request to the device, so that it never runs between another operation's navigation and its writes. Its values SHALL be used only after the page's title row identifies it as the heat pump's status page (`heatp.1 status`).

#### Scenario: Navigation lands on the wrong page
- **WHEN** the navigation ends on a page whose title is not the heat pump's status page
- **THEN** the four fields are `null`, no value from that page is reported, and the request succeeds

#### Scenario: Concurrent setpoint write
- **WHEN** a setpoint write is in progress while a status request arrives
- **THEN** the status request's device traffic, including the status-page navigation, waits until the write has finished

### Requirement: Reading the status page never fails the status request
If the status page cannot be reached, a menu item on its path is missing, or the session expires during the read, the four status-page fields SHALL be `null` and the status request SHALL succeed with every view-page field populated.

#### Scenario: Status page unavailable
- **WHEN** a menu item on the path is missing, or the device returns an error during the navigation
- **THEN** the four fields are `null` and the request succeeds with the view-page fields populated

#### Scenario: Session expires during the walk
- **WHEN** the session expires part-way through the navigation
- **THEN** the four fields are `null` for this request, the request succeeds, and no request is resent against the stale position
