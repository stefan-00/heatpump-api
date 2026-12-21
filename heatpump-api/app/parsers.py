import re

from .models import Buffer, DomesticHotWater, HeatingCircuit, HeatingCircuit2, HeatPumpUnit


def extract_param(html: str, param_id: str) -> str:
    """Return the stripped display text for a parameter by its numeric ID prefix.

    Values are embedded in the view page HTML as:
      <a class="infolink" href="vinfo.rsp?...&id=<id>:<path>">VALUE</a>
    """
    pattern = rf"id={re.escape(param_id)}:[^\"]+\">([^<]+)<"
    match = re.search(pattern, html)
    if not match:
        raise ValueError(f"Parameter {param_id!r} not found in HTML")
    return match.group(1).strip()


def parse_float(text: str) -> float:
    """Extract the value number from a string such as ' 23 °C', '22.6 °C', or a
    label-prefixed 'roomOT1 20.0 °C'.

    HPM value strings may be 'LABEL value unit'; the label can itself contain
    digits (e.g. 'roomOT1'), so the trailing number is the actual value. Using
    the last number is consistent with parse_bool/parse_last_token taking the
    last token (units like °C/Hz/% never contain digits)."""
    matches = re.findall(r"[-+]?\d+\.?\d*", text)
    if not matches:
        raise ValueError(f"No numeric value in {text!r}")
    return float(matches[-1])


def parse_bool(text: str) -> bool:
    """Return True if the last whitespace-separated token is 'on'.

    HPM value strings are 'LABEL   value' or just 'value'; checking the last
    token handles both formats.
    """
    tokens = text.strip().split()
    return bool(tokens) and tokens[-1].lower() == "on"


def parse_last_token(text: str) -> str:
    """Return the last whitespace-separated token (strips any label prefix)."""
    tokens = text.strip().split()
    return tokens[-1] if tokens else ""


def _optional_param(html: str, param_id: str) -> str | None:
    """Like extract_param but returns None instead of raising when absent."""
    try:
        return extract_param(html, param_id)
    except ValueError:
        return None


def parse_text(text: str) -> str:
    """Return the whole display text with whitespace collapsed.

    For multi-word state strings ('no demand', 'Blocked / off'), where
    parse_last_token would keep only the last word."""
    collapsed = " ".join(text.split())
    if not collapsed:
        raise ValueError("Empty text value")
    return collapsed


def parse_on_off(text: str) -> bool:
    """Strict variant of parse_bool: the last token must be 'on' or 'off'."""
    tokens = text.split()
    last = tokens[-1].lower() if tokens else ""
    if last not in ("on", "off"):
        raise ValueError(f"Not an on/off value: {text!r}")
    return last == "on"


def _lenient(html: str, param_id: str, parse):
    """Parse a parameter, returning None when it is absent OR unparseable.

    Used for fields added after the core status: unlike _optional_float, a
    malformed value can never turn a working status into a 502."""
    text = _optional_param(html, param_id)
    if text is None:
        return None
    try:
        return parse(text)
    except ValueError:
        return None


def _optional_float(html: str, param_id: str) -> float | None:
    text = _optional_param(html, param_id)
    return parse_float(text) if text is not None else None


def _optional_bool(html: str, param_id: str) -> bool | None:
    text = _optional_param(html, param_id)
    return parse_bool(text) if text is not None else None


def parse_hp1(html: str) -> HeatPumpUnit:
    """Parse heat pump 1 status from v21.rsp HTML."""
    return HeatPumpUnit(
        on=parse_bool(extract_param(html, "114")),
        heating=parse_bool(extract_param(html, "115")),
        outlet_temp=parse_float(extract_param(html, "111")),
        return_temp=parse_float(extract_param(html, "112")),
        frequency=int(parse_float(extract_param(html, "126"))),
        error_code=parse_last_token(extract_param(html, "125")),
        hc_setpoint=_lenient(html, "109", parse_float),
        dhw_setpoint=_lenient(html, "110", parse_float),
        operating_state=_lenient(html, "88", parse_text),
        heat_demand=_lenient(html, "89", parse_text),
        defrost=_lenient(html, "124", parse_on_off),
        tank_heating=_lenient(html, "117", parse_on_off),
        electric_heater=_lenient(html, "120", parse_on_off),
        booster_heater=_lenient(html, "121", parse_on_off),
        warning=_lenient(html, "123", parse_on_off),
    )


# Timer periods, as the manual names them (HPM_HBInstIB_en.pdf §3.3.4, §3.3.7,
# Table 1.4): OT1..OT4 are occupation times, NO the non-occupation time and SNOT
# the special non-occupation time (holiday). Observed operating-status strings:
# 'nom. oper. OT1', 'nom. oper. OT2' and, for HC2 in winter standby,
# 'red. oper. SNOT'. 'NO' has not been seen on this device (every timer covers
# the whole day with OT1 + OT2) and is accepted on the manual's naming alone.
_PERIODS = frozenset({"OT1", "OT2", "OT3", "OT4", "NO", "SNOT"})


def parse_period(text: str | None) -> str | None:
    """Return the period token from an operating-status string, or None.

    Only the last token is considered, and only an exact member of _PERIODS is
    accepted; the prefix ('nom. oper.', 'red. oper.') is not checked. Anything
    else — an off or frost-protection state, a trailing word — gives None
    rather than a guess."""
    if text is None:
        return None
    token = parse_last_token(text)
    return token if token in _PERIODS else None


def _circuit_period(
    html: str,
    status_id: str,
    timer_id: str,
    setpoints: dict[str, float | None],
) -> dict:
    """The operating/timer strings, the period, and the period's room setpoint.

    `setpoints` maps the periods whose setpoint is on the view page to that
    value; any other period resolves to None (OT3, OT4 and SNOT are only on
    the WEB-RC setpoints page, which the status poll does not navigate to)."""
    operating_status = _lenient(html, status_id, parse_text)
    period = parse_period(operating_status)
    return {
        "operating_status": operating_status,
        "timer_status": _lenient(html, timer_id, parse_text),
        "period": period,
        "active_room_setpoint": setpoints.get(period) if period else None,
    }


def parse_hc1(html: str) -> HeatingCircuit:
    """Parse heating circuit 1 status from v30.rsp HTML.

    room_setpoint (18) is the non-occupation time setpoint (roomNO); room_ot1
    (17) / room_ot2 (169) are the occupation time 1/2 setpoints, parsed
    best-effort. The period fields come from operating status (6) and timer
    status (8).
    """
    room_setpoint = parse_float(extract_param(html, "18"))
    room_ot1 = _optional_float(html, "17")
    room_ot2 = _optional_float(html, "169")
    return HeatingCircuit(
        flow_setpoint=parse_float(extract_param(html, "12")),
        flow_temp=parse_float(extract_param(html, "13")),
        room_setpoint=room_setpoint,
        room_ot1=room_ot1,
        room_ot2=room_ot2,
        pump_on=parse_bool(extract_param(html, "15")),
        valve_position=_lenient(html, "16", parse_float),
        **_circuit_period(
            html, "6", "8", {"OT1": room_ot1, "OT2": room_ot2, "NO": room_setpoint}
        ),
    )


def parse_hc2(html: str) -> HeatingCircuit2:
    """Parse heating circuit 2 status from v3.rsp HTML.

    flow_temp (27) and outdoor_temp (23, delOutT) are confirmed. The rest are
    best-effort (None when absent): flow_setpoint (26), room_setpoint
    (32, roomNO, the non-occupation time setpoint), room_ot1 (31), room_ot2
    (170), pump_on (29), and the period fields from operating status (20) and
    timer status (22).
    """
    room_setpoint = _optional_float(html, "32")
    room_ot1 = _optional_float(html, "31")
    room_ot2 = _optional_float(html, "170")
    return HeatingCircuit2(
        flow_temp=parse_float(extract_param(html, "27")),
        outdoor_temp=parse_float(extract_param(html, "23")),
        flow_setpoint=_optional_float(html, "26"),
        room_setpoint=room_setpoint,
        room_ot1=room_ot1,
        room_ot2=room_ot2,
        pump_on=_optional_bool(html, "29"),
        valve_position=_lenient(html, "30", parse_float),
        **_circuit_period(
            html, "20", "22", {"OT1": room_ot1, "OT2": room_ot2, "NO": room_setpoint}
        ),
    )


def parse_buffer(html: str) -> Buffer:
    """Parse the buffer tank from v100100.rsp HTML.

    temp (61) is shown without a unit ('42.5'); setpoint (59) is 'SP-zone1
    42.0 °C'. Raises ValueError only when neither is present, so the caller can
    treat a wholly unexpected page as 'no buffer data'."""
    if _optional_param(html, "61") is None and _optional_param(html, "59") is None:
        raise ValueError("Neither buffer parameter (61, 59) found in HTML")
    return Buffer(
        temp=_lenient(html, "61", parse_float),
        setpoint=_lenient(html, "59", parse_float),
    )


def parse_dhw(html: str) -> DomesticHotWater:
    """Parse domestic hot water status from v107000.rsp HTML."""
    return DomesticHotWater(
        setpoint=parse_float(extract_param(html, "37")),
        actual_temp=parse_float(extract_param(html, "38")),
    )


_HC_SETPOINT_FIELDS = ("roomOT1", "roomOT2", "roomOT3", "roomOT4", "roomNO", "roomSNOT")


def _mainpane(html: str) -> str:
    m = re.search(r'<!--\s*start_mainpane\s*-->(.*?)<!--\s*end_mainpane\s*-->', html, re.DOTALL | re.IGNORECASE)
    return m.group(1) if m else html


# Page-identity markers. `execset.rsp` addresses a parameter by a
# (branchnr, level) pair that the device resolves relative to the page the
# session last navigated to — the write itself carries nothing identifying the
# circuit. HC1 and HC2 setpoints pages are BOTH (bn=2, lv=4), and both
# setpoint-limitation pages are BOTH (bn=2, lv=5), so the only evidence of
# which page a navigation actually reached is the page's own title row.
CIRCUIT_MARKERS = {"hc1": "heatcirc1", "hc2": "heatcirc2", "hp1": "heatp.1"}
PAGE_SETPOINTS = "setpoints"
PAGE_FLOW_LIMIT = "f-sp.limit"
PAGE_STATUS = "status"


def parse_page_title(html: str) -> str | None:
    """Return the page's self-identifying title row, whitespace-normalised.

    Every WEB-RC page renders its identity as the first row of the mainpane —
    e.g. 'heatCirc1 setpoints', 'heatCirc2 F-SP.limit', 'heatCirc1 funct.'.
    Returns None when no non-empty row can be found.
    """
    pane = _mainpane(html)
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", pane, re.DOTALL | re.IGNORECASE):
        text = re.sub(r"<[^>]+>", " ", tr)
        text = re.sub(r"\s+", " ", text).strip()
        if text:
            return text
    return None


def page_matches(title: str | None, circuit: str, page: str) -> bool:
    """True if `title` identifies the given circuit's given page.

    Matching is case-insensitive and requires BOTH a circuit marker and a page
    marker to be present, rather than exact equality with a full string, so
    cosmetic firmware wording differences do not reject a valid page. The two
    page markers are mutually exclusive across the pages we address: a
    limitation page title ('F-SP.limit') never contains 'setpoints'.
    """
    if not title:
        return False
    marker = CIRCUIT_MARKERS.get(circuit)
    if marker is None:
        return False
    lowered = title.lower()
    return marker in lowered and page in lowered


# Rows of the heat pump's WEB-RC status page (MCR-BMS → heat source → heat
# pump 1 → status, menu 2.2.1.4) that no view page carries. Each row is an
# info.rsp anchor whose text is 'LABEL   value'. `trouble` is also on the page
# but is v21 id 88, exposed as heat_pump.operating_state.
_HP1_STATUS_ROWS = {
    "busStat": "bus_status",
    "troubInd": "trouble_indication",
    "opStatCode": "op_status_code",
    "trbStatCode": "trouble_status_code",
}


def parse_hp1_status(html: str) -> dict[str, str | None]:
    """Extract the heat pump status codes from the WEB-RC status page.

    Rows are matched by their label (the first token), not their position, so
    an inserted row cannot shift a value into the wrong field. A missing row
    gives None for that field. Codes are kept as the device shows them ('04')."""
    result: dict[str, str | None] = dict.fromkeys(_HP1_STATUS_ROWS.values())
    pane = _mainpane(html)
    for m in re.finditer(r'<a[^>]*href=["\']info\.rsp\?[^>]*>([^<]*)</a>', pane, re.IGNORECASE):
        label, _, value = m.group(1).strip().partition(" ")
        field = _HP1_STATUS_ROWS.get(label)
        if field is not None and value.strip():
            result[field] = " ".join(value.split())
    return result


def parse_hc_setpoints(html: str) -> dict[str, float]:
    pane = _mainpane(html)
    result: dict[str, float] = {}
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", pane, re.DOTALL | re.IGNORECASE):
        text = re.sub(r"<[^>]+>", " ", tr)
        text = re.sub(r"\s+", " ", text).strip()
        for name in _HC_SETPOINT_FIELDS:
            if name in text:
                after = text.split(name, 1)[1]
                m = re.search(r"[-+]?\d+\.?\d*", after)
                if m:
                    result[name] = float(m.group())
                break
    return result


_FLOW_LIMIT_FIELDS = ("active", "minFl", "maxFl")


def parse_flow_limit(html: str) -> dict[str, float]:
    """Extract active/minFl/maxFl from the HC2 setpoint-limitation page.

    The page (params 2.5.2.3.6.x) renders one row per parameter, e.g.
    'active 0', 'minFl 2.0 °C', 'maxFl 2.0 °C'. 'active' is 0/1; the flow
    temps are floats. Returns the trailing number per field (consistent with
    parse_float — labels may contain digits, units never do)."""
    pane = _mainpane(html)
    result: dict[str, float] = {}
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", pane, re.DOTALL | re.IGNORECASE):
        text = re.sub(r"<[^>]+>", " ", tr)
        text = re.sub(r"\s+", " ", text).strip()
        for name in _FLOW_LIMIT_FIELDS:
            if re.search(rf"\b{name}\b", text):
                after = text.split(name, 1)[1]
                m = re.search(r"[-+]?\d+\.?\d*", after)
                if m:
                    result[name] = float(m.group())
                break
    return result


def parse_operating_mode(html: str) -> str:
    """Return the current operating mode label from the MS0 selector in v0.rsp HTML.

    Note: v0.rsp does not contain outdoor temperature; that is sourced from v30.rsp
    via extract_param(hc1_html, "9") in the caller.
    """
    ms0_block = re.search(r'name="MS0".*?</select>', html, re.DOTALL)
    if not ms0_block:
        raise ValueError("MS0 operating mode selector not found in HTML")
    match = re.search(r"<option[^>]+selected[^>]*>([^<]+)</option>", ms0_block.group())
    if not match:
        raise ValueError("No selected option found in MS0 selector")
    return match.group(1).strip()
