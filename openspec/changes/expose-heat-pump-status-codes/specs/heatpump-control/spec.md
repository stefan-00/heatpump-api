## ADDED Requirements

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
