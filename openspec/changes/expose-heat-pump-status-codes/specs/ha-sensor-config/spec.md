## ADDED Requirements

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
