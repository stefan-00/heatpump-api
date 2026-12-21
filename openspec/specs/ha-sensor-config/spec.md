# HA Sensor Configuration

## Purpose

Define the documented HA configuration that exposes the heatpump API as native HA entities using only HA's built-in `rest` and `number` integrations. No custom component is required.

## Requirements

### Requirement: Heatpump status is available as HA sensor entities
A `packages/heatpump.yaml` package file SHALL provide ready-to-use HA configuration using HA's `rest` sensor platform to poll `GET /api/v1/status` and expose the following as individual sensor entities: `operating_mode`, `outdoor_temp`, `heat_pump.on`, `heat_pump.heating`, `heat_pump.outlet_temp`, `heat_pump.return_temp`, `heat_pump.frequency`, `heat_pump.error_code`.

#### Scenario: HA polls the status endpoint
- **WHEN** HA's `rest` sensor platform polls `GET http://<ha-host-ip>:8765/api/v1/status` on its `scan_interval`
- **THEN** each configured sensor entity updates to reflect the current value from the JSON response

#### Scenario: Add-on is not running
- **WHEN** the add-on is stopped and HA polls the status endpoint
- **THEN** the sensor entities become `unavailable` (standard HA `rest` sensor behavior on connection failure)

### Requirement: HC1 and DHW status values are available as HA sensor entities
From the same `rest` poll of `GET /api/v1/status`, `packages/heatpump.yaml` SHALL expose the following as individual sensor entities: `heating_circuit_1.flow_setpoint`, `heating_circuit_1.flow_temp`, `heating_circuit_1.room_setpoint`, `heating_circuit_1.pump_on`, `domestic_hot_water.setpoint`, `domestic_hot_water.actual_temp`.

#### Scenario: HC1 and DHW values reach HA
- **WHEN** HA polls `GET /api/v1/status`
- **THEN** each HC1 and DHW sensor entity updates to reflect the current value from the JSON response

### Requirement: Status sensors declare units and device classes
Each status sensor in `packages/heatpump.yaml` SHALL include a `unit_of_measurement` and `device_class` where applicable.

#### Scenario: A sensor carries its unit
- **WHEN** the package is loaded
- **THEN** each status sensor for which a unit and device class apply, such as `outdoor_temp`, declares its `unit_of_measurement` and `device_class`

### Requirement: Integration guide documents package installation
`docs/ha-integration.md` SHALL document how to install the `packages/heatpump.yaml` package.

#### Scenario: User installs the package
- **WHEN** a user follows `docs/ha-integration.md`
- **THEN** the guide tells them how to install the package into HA

### Requirement: HC1 setpoints are available as HA number entities
`packages/heatpump.yaml` SHALL expose all six HC1 setpoints (`roomOT1`, `roomOT2`, `roomOT3`, `roomOT4`, `roomNO`, `roomSNOT`) as writable number entities using HA's `template` number platform backed by `rest_command`. Each entity SHALL read from `GET /api/v1/circuits/hc1/setpoints` and write via `PATCH /api/v1/circuits/hc1/setpoints` with the appropriate JSON body.

#### Scenario: User reads an HC1 setpoint in HA
- **WHEN** HA polls `GET /api/v1/circuits/hc1/setpoints`
- **THEN** each of the six HC1 number entities shows the current setpoint value in °C

#### Scenario: User changes an HC1 setpoint from HA
- **WHEN** a user sets a new value on an HC1 number entity in the HA UI or via automation
- **THEN** HA issues `PATCH /api/v1/circuits/hc1/setpoints` with a JSON body containing the field and new value (e.g. `{"roomOT1": 21.0}`), and the entity state updates to the confirmed value returned by the API

#### Scenario: User sets an out-of-range HC1 value
- **WHEN** a user attempts to set a value outside the device's accepted range via the number entity
- **THEN** the API returns 422 and the entity state remains at the previous value

### Requirement: HC2 setpoints are available as HA number entities
`packages/heatpump.yaml` SHALL expose all six HC2 setpoints (`roomOT1`, `roomOT2`, `roomOT3`, `roomOT4`, `roomNO`, `roomSNOT`) as writable number entities using HA's `template` number platform backed by `rest_command`. Each entity SHALL read from `GET /api/v1/circuits/hc2/setpoints` and write via `PATCH /api/v1/circuits/hc2/setpoints`.

#### Scenario: User reads an HC2 setpoint in HA
- **WHEN** HA polls `GET /api/v1/circuits/hc2/setpoints`
- **THEN** each of the six HC2 number entities shows the current setpoint value in °C

#### Scenario: User changes an HC2 setpoint from HA
- **WHEN** a user sets a new value on an HC2 number entity in the HA UI or via automation
- **THEN** HA issues `PATCH /api/v1/circuits/hc2/setpoints` with a JSON body containing the field and new value, and the entity state updates to the confirmed value returned by the API

### Requirement: Integration guide documents the base URL and polling interval
`docs/ha-integration.md` SHALL document that the HA host's LAN IP (e.g. `http://192.168.1.x:8765`) is required as the base URL when the API runs as an HAOS add-on — `localhost` does NOT work because HA Core and add-ons run in separate Docker containers. The guide SHALL recommend a minimum `scan_interval` of 30 seconds to avoid saturating the single HPM device session.

#### Scenario: User follows the guide on a non-HAOS installation
- **WHEN** a user runs the API as a standalone Docker container on a separate host
- **THEN** the guide instructs them to use that host's IP address or hostname as the base URL

### Requirement: Sensors degrade gracefully when the API returns an error body

When the API returns an error response, the configured HA sensor entities SHALL become `unavailable` rather than logging template errors or showing stale/invalid values.
Each sensor in `packages/heatpump.yaml` SHALL use an `availability` template that checks for the presence of its expected key, AND a `value_template` that itself short-circuits to `none` when the expected key is absent — because HA's `rest` platform still renders `value_template` even when `availability` is false.

#### Scenario: API returns an error body during a poll
- **WHEN** HA polls `GET /api/v1/status` (or a setpoints endpoint) and the response body lacks the expected keys (e.g. an error envelope such as HTTP 502 with a JSON body like `{"detail": "..."}`)
- **THEN** the affected sensor entities become `unavailable` and no `Template variable error` is logged for the missing keys

#### Scenario: API returns a valid payload
- **WHEN** HA polls an endpoint and the response contains the expected keys
- **THEN** each sensor's `availability` template evaluates true and its `value_template` renders the value as normal

### Requirement: Sensor availability templates guard an undefined value_json first
Each sensor's `availability` template SHALL FIRST guard `value_json is defined` and only THEN check for its expected key, so that sensors also become `unavailable` on an empty/non-JSON body or no response at all (a fetch timeout). When a poll times out or returns a non-JSON/empty body, `value_json` is undefined entirely, and dereferencing it (`value_json.key`) or testing membership (`'key' in value_json`) raises `UndefinedError` while rendering the `availability` template itself.

#### Scenario: A poll times out or returns no parseable body
- **WHEN** HA polls an endpoint and the fetch times out or the body is empty/non-JSON, so `value_json` is undefined
- **THEN** the affected sensor entities become `unavailable` and no `UndefinedError` is logged for the `availability` template

### Requirement: Writable number entities degrade gracefully when their source sensor is unavailable

Each of the twelve writable `template` number entities in `packages/heatpump.yaml` SHALL guard its state with an `availability` template that checks `has_value(...)` on the backing setpoint sensor, so that when the sensor is `unavailable` the number entity becomes `unavailable` rather than attempting to coerce the literal string `unavailable` into a number.

#### Scenario: Source setpoint sensor is unavailable
- **WHEN** a number entity's backing sensor (e.g. `sensor.hc1_setpoint_roomno`) is `unavailable`, e.g. because its poll timed out
- **THEN** the number entity becomes `unavailable` and no `invalid number state: unavailable` validation error is logged

#### Scenario: The guard covers every setpoint, not only the breakpoints
- **WHEN** the backing sensor of a `roomNO` or `roomSNOT` number entity (`Room Normal`/`Room Standby`) is `unavailable`
- **THEN** that number entity becomes `unavailable` too: the guard applies to all twelve number entities, not only the optional `roomOT1`–`roomOT4` breakpoints

### Requirement: HA fetch timeouts accommodate slow setpoint reads and writes

`packages/heatpump.yaml` SHALL set an explicit `timeout` on every `rest` resource and on every `rest_command`, sized comfortably above the API's per-request budget (default 15 seconds), so that slow-but-successful setpoint operations complete within a single HA call instead of being aborted. The HPM setpoint endpoints traverse stateful WEB-RC navigation serialized on a single device session, so a read or write can take substantially longer than the default HA fetch timeout of 10 seconds.

#### Scenario: A setpoint write takes longer than the HA default timeout
- **WHEN** a user sets a number entity and the `rest_command` PATCH to the setpoint endpoint takes longer than 10 seconds but completes within the configured `timeout`
- **THEN** HA completes the call successfully and no `Timeout when calling resource` error is logged

#### Scenario: A setpoint read takes longer than the HA default timeout
- **WHEN** HA polls a setpoint resource and the response takes longer than 10 seconds but completes within the configured `timeout`
- **THEN** the fetch succeeds and the setpoint sensors update normally

### Requirement: Setpoint resources may poll less often than the status resource
`packages/heatpump.yaml` SHALL NOT be required to poll the setpoint `rest` resources as often as the status resource: they MAY poll on a longer `scan_interval`, because setpoints are writable configuration values that change rarely, which also reduces contention on the device session.

#### Scenario: Setpoints polled on a longer interval
- **WHEN** the setpoint `rest` resources are configured with a longer `scan_interval` than the status resource
- **THEN** the setpoint sensors update on that longer interval and the status sensors keep their own

### Requirement: Heat-source, buffer and mixing-valve values are available as HA entities
`packages/heatpump.yaml` SHALL expose the new status values from the same `rest` poll of `GET /api/v1/status`. These entities are:

- sensors, with `°C` and device class `temperature`:
  - `heat_pump.hc_setpoint`;
  - `buffer.temp` and `buffer.setpoint`;
- sensors, with unit `%`:
  - `heating_circuit_1.valve_position`;
  - `heating_circuit_2.valve_position`;
- text sensors: `heat_pump.operating_state` and `heat_pump.heat_demand`;
- a binary sensor: `heat_pump.defrost`.

#### Scenario: New values reach HA
- **WHEN** HA polls `GET /api/v1/status` and the response contains the new fields
- **THEN** each new entity updates to the value from the response

### Requirement: Heat-source, buffer and mixing-valve entities follow the package naming
The heat-source, buffer and mixing-valve entities SHALL follow the naming of the existing package entities: names start with `Heatpump`, `HC1` or `HC2`, and `unique_id`s start with `heatpump_`. That way they are recorded in InfluxDB the same way as the existing heatpump sensors.

#### Scenario: New values reach InfluxDB
- **WHEN** HA polls `GET /api/v1/status` and the new entities update
- **THEN** each new entity's history appears in InfluxDB alongside the existing heatpump sensors

### Requirement: Null heat-source, buffer and mixing-valve values are not shown as zero
A heat-source, buffer or mixing-valve value the API returns as `null` SHALL make its entity `unavailable` or `unknown`, and SHALL NOT make it `0`.

#### Scenario: A new value is null
- **WHEN** the status response contains `null` for one of the new values, such as `"buffer": null`
- **THEN** the corresponding entities show `unavailable` or `unknown` rather than `0`, and the other entities keep updating

### Requirement: Operating period and active room setpoint are available as HA entities
`packages/heatpump.yaml` SHALL expose, for HC1 and HC2, the circuit's operating period and the room setpoint in force.
The operating period SHALL be a text sensor per circuit, "HC1 Operating Period" / "HC2 Operating Period", from the `period` field of the existing `GET /api/v1/status` poll. It SHALL carry the raw `operating_status` and `timer_status` strings as attributes.

#### Scenario: Period's setpoint is on the status page
- **WHEN** the status poll reports HC1 `period = OT2` and `active_room_setpoint = 18.0`
- **THEN** `sensor.hc1_operating_period` is `OT2` and `sensor.hc1_active_room_setpoint` is `18.0`

### Requirement: Active room setpoint is a temperature sensor per circuit
Each circuit's room setpoint in force SHALL be a temperature sensor, "HC1 Active Room Setpoint" / "HC2 Active Room Setpoint", with entity_ids `sensor.hc1_active_room_setpoint` and `sensor.hc2_active_room_setpoint`, unit `°C` and device class `temperature`.

#### Scenario: Active-setpoint sensors exist
- **WHEN** the package is loaded in HA
- **THEN** `sensor.hc1_active_room_setpoint` and `sensor.hc2_active_room_setpoint` exist with unit `°C` and device class `temperature`

### Requirement: Active room setpoint falls back to the period's setpoint sensor
The active room setpoint's value SHALL be the API's `active_room_setpoint` when that is not `null`; otherwise, when the period is known, the value of that circuit's existing setpoint sensor for the period (`sensor.hcN_setpoint_room<period>`, from the `/setpoints` poll).

#### Scenario: Period's setpoint is only on the setpoints page
- **WHEN** the status poll reports HC2 `period = SNOT` with `active_room_setpoint = null`, and `sensor.hc2_setpoint_roomsnot` is `2.0`
- **THEN** `sensor.hc2_active_room_setpoint` is `2.0`

### Requirement: Active room setpoint is never zero and is recorded in InfluxDB
The active-setpoint entity SHALL be `unavailable` or `unknown`, never `0`, when the period is unknown or no source has a value. The entity_ids SHALL match the existing `sensor.hc1_*` / `sensor.hc2_*` patterns so InfluxDB records them without a configuration change.

#### Scenario: Period unknown
- **WHEN** the status poll reports `period = null` for a circuit
- **THEN** that circuit's active-setpoint sensor is `unavailable` or `unknown`, and the operating-period sensor shows no period while its attributes still carry the raw strings

### Requirement: roomNO-backed entities are named for what they hold
The entities backed by the `roomNO` setpoint SHALL be named for the non-occupation-time setpoint: the status sensors "HC1 Room Setpoint" and "HC2 Room Setpoint" SHALL be renamed to "HC1 Room Setpoint NO" and "HC2 Room Setpoint NO". The writable number entities for `roomNO` and `roomSNOT` SHALL be named for non-occupation and special non-occupation (holiday) time rather than "Normal" and "Standby".

#### Scenario: Number entities named for non-occupation time
- **WHEN** the updated package is loaded in HA
- **THEN** the `roomNO` and `roomSNOT` number entities' friendly names refer to non-occupation and special non-occupation (holiday) time, not "Normal" and "Standby"

### Requirement: Renaming roomNO-backed entities keeps their ids
Renaming SHALL change only friendly names: `unique_id`s and entity_ids SHALL stay as they are, because InfluxDB history and dashboards are keyed on the entity_id.

#### Scenario: Renamed sensor keeps its history
- **WHEN** the updated package is loaded in HA
- **THEN** `sensor.hc1_room_setpoint` still exists under that entity_id, shows the friendly name "HC1 Room Setpoint NO", and its InfluxDB series continues without a break

### Requirement: Tank-heating, heater and DHW-setpoint values are available as HA entities
`packages/heatpump.yaml` SHALL expose the tank-heating, heater and DHW-setpoint status values from the same `rest` poll of `GET /api/v1/status`. These entities are:

- binary sensors: `heat_pump.tank_heating`, `heat_pump.electric_heater` and `heat_pump.booster_heater`;
- a sensor with `°C` and device class `temperature`: `heat_pump.dhw_setpoint`, named `Heatpump DHW Setpoint` so that its entity id is `sensor.heatpump_dhw_setpoint`.

#### Scenario: New values reach HA
- **WHEN** HA polls `GET /api/v1/status` and the response contains `heat_pump.tank_heating`, `heat_pump.electric_heater`, `heat_pump.booster_heater` and `heat_pump.dhw_setpoint`
- **THEN** each of the four entities updates to the value from the response, and the existing `sensor.dhw_setpoint` keeps showing `domestic_hot_water.setpoint`

### Requirement: Heatpump DHW Setpoint stays separate from DHW Setpoint
`Heatpump DHW Setpoint` SHALL NOT reuse the name or `unique_id` of the existing `DHW Setpoint` sensor (`sensor.dhw_setpoint`, the controller's own tank setpoint), so the two can't be mixed up and neither replaces the other's history.

#### Scenario: Both DHW setpoint sensors coexist
- **WHEN** the package is loaded in HA
- **THEN** `sensor.heatpump_dhw_setpoint` and `sensor.dhw_setpoint` both exist with different names and `unique_id`s, and each keeps its own history

### Requirement: Tank-heating, heater and DHW-setpoint entities follow the package naming and handle null
The tank-heating, heater and DHW-setpoint entities SHALL follow the naming of the existing package entities: names start with `Heatpump`, and `unique_id`s start with `heatpump_`. A value the API returns as `null` SHALL make its entity `unavailable` or `unknown`, and SHALL NOT make it `0` or `off`.

#### Scenario: A new value is null
- **WHEN** the status response contains `"booster_heater": null`
- **THEN** the booster heater entity shows `unavailable` or `unknown` rather than `off`, and the other entities keep updating

### Requirement: Heat pump warning and status codes are available as HA entities
`packages/heatpump.yaml` SHALL expose, from the same `rest` poll of `GET /api/v1/status`, a binary sensor with device class `problem` for `heat_pump.warning` named `Heatpump Warning`, and text sensors for `bus_status`, `trouble_indication`, `op_status_code` and `trouble_status_code` named `Heatpump Bus Status`, `Heatpump Trouble Indication`, `Heatpump Op Status Code` and `Heatpump Trouble Status Code`.

#### Scenario: New values reach HA
- **WHEN** HA polls `GET /api/v1/status` and the response contains `warning = false` and `op_status_code = "04"`
- **THEN** `binary_sensor.heatpump_warning` is `off` and `sensor.heatpump_op_status_code` is `04`

#### Scenario: Status page unreadable
- **WHEN** the response contains `"trouble_status_code": null`
- **THEN** `sensor.heatpump_trouble_status_code` is `unavailable` and the other heat pump entities keep updating

### Requirement: The new entities are recorded in InfluxDB without config changes
The new entities' names SHALL start with `Heatpump` and their `unique_id`s with `heatpump_`, so their entity ids fall under the `sensor.heatpump_*` / `binary_sensor.heatpump_*` globs that select entities for InfluxDB.

#### Scenario: Entity ids match the globs
- **WHEN** the package is loaded
- **THEN** the five entity ids start with `sensor.heatpump_` or `binary_sensor.heatpump_`

### Requirement: Status codes stay strings
The code sensors SHALL keep the device's string (`04`, not `4`) and SHALL NOT declare a unit or a numeric state class.

#### Scenario: Leading zero kept
- **WHEN** the response contains `"op_status_code": "04"`
- **THEN** the entity's state is `04` (HA's InfluxDB integration then records it as the number 4, as it does any numeric-looking state; a non-numeric code is recorded as a string state)
