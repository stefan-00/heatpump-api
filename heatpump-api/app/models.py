from __future__ import annotations

from pydantic import BaseModel, ConfigDict, model_validator


class HeatPumpUnit(BaseModel):
    on: bool
    heating: bool
    outlet_temp: float
    return_temp: float
    frequency: int
    error_code: str
    # Heat-source demand (v21.rsp), best-effort. hc_setpoint and dhw_setpoint
    # are what the HPM asks the heat pump for; the device shows a low
    # placeholder (seen: 2 °C) while there is no demand, and it is reported
    # as-is. dhw_setpoint is not domestic_hot_water.setpoint, the HPM's own
    # tank setpoint.
    hc_setpoint: float | None = None
    dhw_setpoint: float | None = None
    operating_state: str | None = None
    heat_demand: str | None = None
    defrost: bool | None = None
    # Tank mode and the Aquarea's heaters: electric_heater is the backup
    # heater, booster_heater the tank's immersion heater. Both come from the
    # Aquarea over its bus and are unverified against the real relays.
    tank_heating: bool | None = None
    electric_heater: bool | None = None
    booster_heater: bool | None = None
    # Stat-Warning (id 123): the Aquarea's warning flag, read alongside the
    # heaters. Watched for the protective stops that precede an F25 latch.
    warning: bool | None = None
    # From the WEB-RC status page (heatp.1 status), not a view page; all None
    # when that page could not be read. Codes are raw strings ('04', '00').
    bus_status: str | None = None
    trouble_indication: str | None = None
    op_status_code: str | None = None
    trouble_status_code: str | None = None


class HeatingCircuit(BaseModel):
    flow_setpoint: float
    flow_temp: float
    room_setpoint: float  # non-occupation time (roomNO), not "nominal"
    room_ot1: float | None = None
    room_ot2: float | None = None
    pump_on: bool
    valve_position: float | None = None  # mixing valve Y-contr., %
    # Timer period in force, best-effort. period is OT1..OT4, NO or SNOT, taken
    # from operating_status; active_room_setpoint is that period's room setpoint
    # when it is on the view page (OT1, OT2, NO), else None.
    operating_status: str | None = None
    timer_status: str | None = None
    period: str | None = None
    active_room_setpoint: float | None = None


class HeatingCircuit2(BaseModel):
    """HC2 status (pool heating) from v3.rsp.

    flow_temp (27) and outdoor_temp (23, delOutT) are confirmed against the
    device. The remaining fields are parsed best-effort and resolve to None if
    the param is not present, so a missing/incorrect ID can never break the
    confirmed fields. room_setpoint is the non-occupation time setpoint
    (roomNO, id 32)."""

    flow_temp: float
    outdoor_temp: float
    flow_setpoint: float | None = None
    room_setpoint: float | None = None
    room_ot1: float | None = None
    room_ot2: float | None = None
    pump_on: bool | None = None
    valve_position: float | None = None  # mixing valve Y-contr., %
    operating_status: str | None = None
    timer_status: str | None = None
    period: str | None = None
    active_room_setpoint: float | None = None


class DomesticHotWater(BaseModel):
    setpoint: float
    actual_temp: float


class Buffer(BaseModel):
    """Buffer tank (v100100.rsp), best-effort."""

    temp: float | None = None
    setpoint: float | None = None  # zone 1 (SP-zone1)


class SystemStatus(BaseModel):
    operating_mode: str
    outdoor_temp: float
    heat_pump: HeatPumpUnit
    heating_circuit_1: HeatingCircuit
    heating_circuit_2: HeatingCircuit2 | None = None
    domestic_hot_water: DomesticHotWater
    buffer: Buffer | None = None


class ErrorResponse(BaseModel):
    detail: str


class HcSetpoints(BaseModel):
    roomOT1: float | None = None
    roomOT2: float | None = None
    roomOT3: float | None = None
    roomOT4: float | None = None
    roomNO: float | None = None
    roomSNOT: float | None = None


class HcSetpointsPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    roomOT1: float | None = None
    roomOT2: float | None = None
    roomOT3: float | None = None
    roomOT4: float | None = None
    roomNO: float | None = None
    roomSNOT: float | None = None


class FlowLimit(BaseModel):
    """HC2 flow-temperature limitation ("setpoint limitation" function).

    When active, the device clamps the effective flow setpoint to
    [min_flow, max_flow], so min_flow acts as a floor that lets HC2 (pool
    heating) demand heat regardless of the weather-curve / outdoor temperature.
    """

    active: bool
    min_flow: float
    max_flow: float


class FlowLimitPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # flow_setpoint is the flow-temperature floor (minFl); writing it manages
    # max_flow (the device requires max_flow > min_flow) and, unless `active` is
    # given explicitly, enables the limitation. `active` toggles the limitation
    # on/off independently. At least one of the two must be provided.
    flow_setpoint: float | None = None
    active: bool | None = None

    @model_validator(mode="after")
    def _require_one(self) -> "FlowLimitPatch":
        if self.flow_setpoint is None and self.active is None:
            raise ValueError("provide at least one of 'flow_setpoint' or 'active'")
        return self
