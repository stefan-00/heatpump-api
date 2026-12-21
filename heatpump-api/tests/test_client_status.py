"""get_status against a stubbed session that serves captured view pages."""
import asyncio

import httpx
import pytest
from fastapi import HTTPException

from app.client import HeatpumpClient
from app.session import SessionExpiredError
from tests.conftest import FIXTURES


def _menu(*links):
    """A WEB-RC menu page with the given (label, branchnr, level) child links."""
    rows = "".join(
        f'<tr><td><a href="menue.rsp?sessionid=SID&branchnr={bn}&level={lv}">{label}</a></td></tr>'
        for label, bn, lv in links
    )
    return f"<html><!-- start_mainpane --><table>{rows}</table><!-- end_mainpane --></html>"


# The walk MCR-BMS -> heat source -> heat pump 1 -> status, keyed by the
# (branchnr, level) each menue.rsp request selects. Positions match the device.
MENU = {
    ("1", "0"): _menu(("heatCirc.", "1", "1"), ("MCR-BMS", "2", "1")),
    ("2", "1"): _menu(("timers", "1", "2"), ("heat source", "2", "2")),
    ("2", "2"): _menu(("heat pump 1", "1", "3")),
    ("1", "3"): _menu(("curValue", "1", "4"), ("setpoints", "2", "4"), ("status", "4", "4")),
}


class FixtureSession:
    """Serves tests/fixtures/<page>.html for GET <base>/<page>.rsp, and the
    MENU tree (ending in the captured hp1_status page) for menue.rsp."""

    def __init__(self, overrides=None, fail=None, menu=None, menu_fail=None):
        self._overrides = overrides or {}
        self._fail = fail
        self._menu = {**MENU, ("4", "4"): (FIXTURES / "hp1_status.html").read_text(encoding="latin-1")}
        self._menu.update(menu or {})
        self._menu_fail = menu_fail
        self.requested = []
        self.generation = 1

    async def request(self, method, url, **kwargs):
        name = url.rsplit("/", 1)[-1].removesuffix(".rsp")
        if name == "menue":
            pos = (kwargs["params"]["branchnr"], kwargs["params"]["level"])
            self.requested.append((method, name, pos))
            assert kwargs.get("retry_on_expiry") is False
            if self._menu_fail is not None and pos == self._menu_fail[0]:
                raise self._menu_fail[1]
            return httpx.Response(200, content=self._menu.get(pos, _menu()).encode("latin-1"))
        self.requested.append((method, name))
        if name == self._fail:
            raise httpx.ConnectError("connection refused")
        body = self._overrides.get(name)
        if body is None:
            body = (FIXTURES / f"{name}.html").read_text(encoding="latin-1")
        return httpx.Response(200, content=body.encode("latin-1"))


def _status(session):
    return asyncio.run(HeatpumpClient(session).get_status())


def test_status_includes_new_values():
    status = _status(FixtureSession()).model_dump()
    assert status["heat_pump"]["hc_setpoint"] == 42.0
    assert status["heat_pump"]["operating_state"] == "normal"
    assert status["heat_pump"]["heat_demand"] == "dem. HC2"
    assert status["heat_pump"]["defrost"] is False
    assert status["heat_pump"]["dhw_setpoint"] == 2.0
    assert status["heat_pump"]["tank_heating"] is False
    assert status["heat_pump"]["electric_heater"] is False
    assert status["heat_pump"]["booster_heater"] is False
    assert status["heat_pump"]["warning"] is False
    assert status["buffer"] == {"temp": 35.7, "setpoint": 42.0}
    assert status["heating_circuit_1"]["valve_position"] == 0.0
    assert status["heating_circuit_2"]["valve_position"] == 100.0


def test_unparseable_buffer_page_gives_null_buffer():
    status = _status(FixtureSession(overrides={"v100100": "<html>unexpected</html>"}))
    assert status.buffer is None
    assert status.heat_pump.outlet_temp == 37.0


def test_unreachable_buffer_page_is_502():
    with pytest.raises(HTTPException) as exc:
        _status(FixtureSession(fail="v100100"))
    assert exc.value.status_code == 502


def test_status_includes_period_without_extra_device_traffic():
    session = FixtureSession()
    status = _status(session).model_dump()
    hc1, hc2 = status["heating_circuit_1"], status["heating_circuit_2"]
    assert (hc1["period"], hc1["active_room_setpoint"]) == ("OT2", 18.0)
    assert hc1["operating_status"] == "nom. oper. OT2"
    assert (hc2["period"], hc2["active_room_setpoint"]) == ("OT1", 27.0)
    assert hc2["timer_status"] == "timer-OT1 ------B---"
    # The same six view pages as before; the only navigation is the status walk.
    view_pages = [r for r in session.requested if r[1] != "menue"]
    assert sorted(view_pages) == sorted(
        ("GET", page) for page in ("v21", "v30", "v3", "v107000", "v0", "v100100")
    )


# --- heat pump status codes from the WEB-RC status page ----------------------

_CODES = ("bus_status", "trouble_indication", "op_status_code", "trouble_status_code")


def _codes(status):
    return {k: getattr(status.heat_pump, k) for k in _CODES}


def test_status_includes_status_codes_via_menu_walk():
    session = FixtureSession()
    status = _status(session)
    assert _codes(status) == {
        "bus_status": "no error",
        "trouble_indication": "normal",
        "op_status_code": "04",
        "trouble_status_code": "00",
    }
    # Six view pages, then a five-step walk from root, all GETs. No info.rsp
    # range reads and no execset.
    assert [r[2] for r in session.requested if r[1] == "menue"] == [
        ("1", "0"), ("2", "1"), ("2", "2"), ("1", "3"), ("4", "4"),
    ]
    assert len(session.requested) == 11
    assert {r[0] for r in session.requested} == {"GET"}


def test_wrong_status_page_title_gives_null_codes():
    setpoints = "<!-- start_mainpane --><table><tr><th>heatCirc1 setpoints</th></tr>" \
                '<tr><td><a href="info.rsp?branchnr=6&level=4">opStatCode 99</a></td></tr>' \
                "</table><!-- end_mainpane -->"
    status = _status(FixtureSession(menu={("4", "4"): setpoints}))
    assert set(_codes(status).values()) == {None}
    assert status.heat_pump.outlet_temp == 37.0


def test_missing_menu_label_gives_null_codes():
    status = _status(FixtureSession(menu={("2", "2"): _menu(("heat pump 2", "2", "3"))}))
    assert set(_codes(status).values()) == {None}
    assert status.heat_pump.frequency == 41


@pytest.mark.parametrize(
    "error",
    [SessionExpiredError("expired mid-walk"), httpx.ReadTimeout("slow")],
    ids=["session-expired", "request-error"],
)
def test_error_during_walk_gives_null_codes_without_resend(error):
    session = FixtureSession(menu_fail=(("2", "2"), error))
    status = _status(session)
    assert set(_codes(status).values()) == {None}
    assert status.heat_pump.warning is False
    walk = [r[2] for r in session.requested if r[1] == "menue"]
    assert walk == [("1", "0"), ("2", "1"), ("2", "2")]  # stops; nothing resent


def test_status_waits_for_a_setpoint_operation_holding_the_lock():
    async def scenario():
        session = FixtureSession()
        client = HeatpumpClient(session)
        await client._device_lock.acquire()  # a setpoint write in progress
        task = asyncio.create_task(client.get_status())
        for _ in range(20):
            await asyncio.sleep(0)
        assert session.requested == []
        client._device_lock.release()
        status = await task
        assert status.heat_pump.op_status_code == "04"
    asyncio.run(scenario())
