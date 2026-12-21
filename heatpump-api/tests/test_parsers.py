"""Parser tests against view pages captured from the live HPM on 2026-09-25.

Captured state: compressor at 41 Hz on HC2 (pool) demand, the HPM asking the
heat pump for 42 °C while the outlet reads 37 °C; HC1 valve closed and HC2 valve
fully open. setp.DHW reads the 2 °C no-demand placeholder.

Regenerate with research/probe_view_pages.py --save; the expected values below
then need updating to match.
"""
import re

import pytest

from app.parsers import (
    PAGE_SETPOINTS,
    PAGE_STATUS,
    extract_param,
    page_matches,
    parse_hp1_status,
    parse_page_title,
    parse_buffer,
    parse_dhw,
    parse_hc1,
    parse_hc2,
    parse_hp1,
    parse_period,
    parse_text,
)


def _replace_value(html: str, param_id: str, value: str) -> str:
    """Replace one parameter's display text, leaving the rest of the page intact."""
    return re.sub(
        rf'(id={re.escape(param_id)}:[^"]+">)[^<]+(<)', rf"\g<1>{value}\g<2>", html, count=1
    )


def _drop_param(html: str, param_id: str) -> str:
    """Remove one parameter's anchor entirely, as a firmware change might."""
    return re.sub(rf'<a[^>]*id={re.escape(param_id)}:[^"]+"[^>]*>[^<]*</a>', "", html)


# --- 2.1 helpers ----------------------------------------------------------

def test_parse_text_keeps_multi_word_values():
    assert parse_text("  no   demand ") == "no demand"
    assert parse_text("Blocked / off") == "Blocked / off"


def test_param_16_does_not_match_169(page):
    html = page("v30")
    assert extract_param(html, "16") == "0 %"
    assert "roomOT2" in extract_param(html, "169")


def test_malformed_new_value_becomes_none(page):
    html = _replace_value(page("v21"), "109", "setpointHC   --- °C")
    assert parse_hp1(html).hc_setpoint is None


def test_malformed_defrost_becomes_none(page):
    html = _replace_value(page("v21"), "124", "Stat-Defrost   ???")
    assert parse_hp1(html).defrost is None


# --- 2.2 heat-source demand -----------------------------------------------

def test_hp1_heat_source_values(page):
    hp = parse_hp1(page("v21"))
    assert hp.hc_setpoint == 42.0
    assert hp.operating_state == "normal"
    assert hp.heat_demand == "dem. HC2"
    assert hp.defrost is False


# --- tank heating, heaters and DHW setpoint -------------------------------

def test_hp1_tank_and_heater_values(page):
    hp = parse_hp1(page("v21"))
    assert (hp.tank_heating, hp.electric_heater, hp.booster_heater) == (False,) * 3
    assert hp.dhw_setpoint == 2.0  # no-demand placeholder, reported as-is


def test_hp1_warning_off_in_capture(page):
    assert parse_hp1(page("v21")).warning is False


def test_malformed_or_missing_warning_becomes_none(page):
    hp = parse_hp1(_replace_value(page("v21"), "123", "Stat-Warning   ???"))
    assert hp.warning is None
    hp = parse_hp1(_drop_param(page("v21"), "123"))
    assert hp.warning is None
    assert hp.outlet_temp == 37.0


@pytest.mark.parametrize(
    "param_id, label, field",
    [
        ("117", "OP-TANK", "tank_heating"),
        ("120", "Stat-Heater", "electric_heater"),
        ("121", "Stat-Booster", "booster_heater"),
        ("123", "Stat-Warning", "warning"),
    ],
)
def test_hp1_heater_reads_on(page, param_id, label, field):
    html = _replace_value(page("v21"), param_id, f"{label}                     on")
    assert getattr(parse_hp1(html), field) is True


def test_malformed_tank_and_heater_values_become_none(page):
    html = page("v21")
    html = _replace_value(html, "110", "setp.DHW   --- °C")
    html = _replace_value(html, "117", "OP-TANK   ???")
    html = _replace_value(html, "120", "Stat-Heater   ???")
    html = _replace_value(html, "121", "Stat-Booster   ???")
    hp = parse_hp1(html)
    assert (hp.dhw_setpoint, hp.tank_heating, hp.electric_heater, hp.booster_heater) == (None,) * 4
    assert hp.outlet_temp == 37.0


# --- 2.3 mixing valves ----------------------------------------------------

def test_valve_positions(page):
    assert parse_hc1(page("v30")).valve_position == 0.0
    assert parse_hc2(page("v3")).valve_position == 100.0


# --- 2.4 buffer -----------------------------------------------------------

def test_buffer_values(page):
    buffer = parse_buffer(page("v100100"))
    assert buffer.temp == 35.7  # shown without a unit
    assert buffer.setpoint == 42.0  # 'SP-zone1 42.0 °C': last number, not the '1'


def test_buffer_with_one_param_missing(page):
    buffer = parse_buffer(_drop_param(page("v100100"), "61"))
    assert buffer.temp is None
    assert buffer.setpoint == 42.0


def test_buffer_with_no_params_raises(page):
    html = _drop_param(_drop_param(page("v100100"), "61"), "59")
    with pytest.raises(ValueError):
        parse_buffer(html)


# --- 2.5 existing fields unchanged ----------------------------------------

def test_existing_fields_still_populated(page):
    hp = parse_hp1(page("v21"))
    assert (hp.on, hp.heating) == (True, True)
    assert (hp.outlet_temp, hp.return_temp) == (37.0, 32.0)
    assert (hp.frequency, hp.error_code) == (41, "---")

    hc1 = parse_hc1(page("v30"))
    assert (hc1.flow_setpoint, hc1.flow_temp, hc1.room_setpoint) == (20.5, 20.2, 20.0)
    assert (hc1.room_ot1, hc1.room_ot2, hc1.pump_on) == (18.0, 18.0, True)

    hc2 = parse_hc2(page("v3"))
    assert (hc2.flow_temp, hc2.outdoor_temp, hc2.flow_setpoint) == (23.2, 12.0, 42.0)
    assert (hc2.room_setpoint, hc2.room_ot1, hc2.room_ot2, hc2.pump_on) == (10.0, 27.0, 27.0, True)


def test_missing_new_values_leave_core_fields_intact(page):
    html = page("v21")
    for param_id in ("109", "110", "88", "89", "124", "117", "120", "121"):
        html = _drop_param(html, param_id)
    hp = parse_hp1(html)
    assert (hp.hc_setpoint, hp.operating_state, hp.heat_demand, hp.defrost) == (None,) * 4
    assert (hp.dhw_setpoint, hp.tank_heating, hp.electric_heater, hp.booster_heater) == (None,) * 4
    assert hp.outlet_temp == 37.0

    hc1 = parse_hc1(_drop_param(page("v30"), "16"))
    assert hc1.valve_position is None
    assert hc1.flow_temp == 20.2


# --- timer period and active room setpoint --------------------------------
#
# The captures cover 'nom. oper. OT2' (HC1) and 'nom. oper. OT1' (HC2). Other
# states are substituted into those pages: 'red. oper. SNOT' /
# 'timer-SNOT ----------' were read live from HC2 on 2026-10-05, during its
# winter standby; 'red. oper. NO' has never been observed and
# follows that shape on the manual's naming.

@pytest.mark.parametrize(
    "text, expected",
    [
        ("nom. oper. OT1     ", "OT1"),
        ("nom. oper. OT2", "OT2"),
        ("red. oper. SNOT", "SNOT"),
        ("red. oper. NO", "NO"),
        ("frost prot.", None),
        ("off", None),
        ("nom. oper. OT1 extra", None),
        ("nom. oper. ot1", None),
        ("", None),
        (None, None),
    ],
)
def test_parse_period(text, expected):
    assert parse_period(text) == expected


def test_hc1_period_from_capture(page):
    hc1 = parse_hc1(page("v30"))
    assert hc1.operating_status == "nom. oper. OT2"
    assert hc1.timer_status == "timer-OT2 ----------"
    assert (hc1.period, hc1.active_room_setpoint) == ("OT2", 18.0)


def test_hc2_period_from_capture(page):
    hc2 = parse_hc2(page("v3"))
    assert hc2.operating_status == "nom. oper. OT1"
    assert hc2.timer_status == "timer-OT1 ------B---"
    assert (hc2.period, hc2.active_room_setpoint) == ("OT1", 27.0)


def test_hc2_snot_has_period_but_no_view_page_setpoint(page):
    html = _replace_value(page("v3"), "20", "red. oper. SNOT")
    html = _replace_value(html, "22", "timer-SNOT ----------")
    hc2 = parse_hc2(html)
    assert (hc2.operating_status, hc2.timer_status) == ("red. oper. SNOT", "timer-SNOT ----------")
    assert (hc2.period, hc2.active_room_setpoint) == ("SNOT", None)


def test_hc1_no_resolves_to_room_setpoint(page):
    hc1 = parse_hc1(_replace_value(page("v30"), "6", "red. oper. NO"))
    assert (hc1.period, hc1.active_room_setpoint) == ("NO", 20.0)


def test_unknown_operating_status_keeps_raw_string(page):
    hc1 = parse_hc1(_replace_value(page("v30"), "6", "frost prot."))
    assert hc1.operating_status == "frost prot."
    assert (hc1.period, hc1.active_room_setpoint) == (None, None)
    assert hc1.flow_temp == 20.2


def test_period_with_its_setpoint_missing(page):
    hc1 = parse_hc1(_drop_param(page("v30"), "169"))
    assert (hc1.period, hc1.active_room_setpoint) == ("OT2", None)


def test_missing_period_params_leave_other_fields_intact(page):
    hc1 = parse_hc1(_drop_param(_drop_param(page("v30"), "6"), "8"))
    assert (hc1.operating_status, hc1.timer_status, hc1.period, hc1.active_room_setpoint) == (None,) * 4
    assert (hc1.flow_setpoint, hc1.flow_temp, hc1.room_setpoint) == (20.5, 20.2, 20.0)
    assert (hc1.room_ot1, hc1.room_ot2, hc1.pump_on, hc1.valve_position) == (18.0, 18.0, True, 0.0)

    hc2 = parse_hc2(_drop_param(_drop_param(page("v3"), "20"), "22"))
    assert (hc2.operating_status, hc2.timer_status, hc2.period, hc2.active_room_setpoint) == (None,) * 4
    assert (hc2.flow_temp, hc2.room_setpoint, hc2.room_ot1, hc2.valve_position) == (23.2, 10.0, 27.0, 100.0)


# --- heat pump WEB-RC status page (heatp.1 status, menu 2.2.1.4) ------------
# Captured 2026-12-21 at 63 Hz under HC1 demand.

def test_hp1_status_page_values(page):
    assert parse_hp1_status(page("hp1_status")) == {
        "bus_status": "no error",
        "trouble_indication": "normal",
        "op_status_code": "04",
        "trouble_status_code": "00",
    }


def test_hp1_status_page_missing_row_gives_none_for_that_field(page):
    html = re.sub(r"<a[^>]*>trbStatCode[^<]*</a>", "", page("hp1_status"))
    values = parse_hp1_status(html)
    assert values["trouble_status_code"] is None
    assert values["op_status_code"] == "04"


def test_hp1_status_page_title_matches_only_itself(page):
    title = parse_page_title(page("hp1_status"))
    assert page_matches(title, "hp1", PAGE_STATUS)
    assert not page_matches(title, "hc1", PAGE_SETPOINTS)
    assert not page_matches(title, "hc2", PAGE_SETPOINTS)
    assert not page_matches("heatCirc1 setpoints", "hp1", PAGE_STATUS)
    assert not page_matches("heatCirc2 F-SP.limit", "hp1", PAGE_STATUS)
