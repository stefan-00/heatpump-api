"""SessionManager against a mock HPM: login, release and the full session pool.

The HPM's pool holds about two sessions. `GET /` hands out a session id in its
302, or redirects to `sorry.rsp` when the pool is full (observed 2026-12-21 and
2026-12-26). These tests drive the real login/request code through
httpx.MockTransport rather than stubbing it.
"""
import asyncio

import httpx
import pytest
from fastapi import FastAPI, HTTPException

import app.session as session_mod
from app.session import SessionManager, SessionPoolFullError, StartupError


class MockHPM:
    def __init__(self, pool_full=False, login_error=None, reject_login=False, login_pool_full=False):
        self.pool_full = pool_full
        self.login_pool_full = login_pool_full
        self.login_error = login_error
        self.reject_login = reject_login
        self.requests: list[tuple[str, str, str | None]] = []
        self.valid: set[str] = set()
        self._next = 0xA0

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        sid = request.url.params.get("sessionid")
        if sid is None and request.method == "POST":
            sid = dict(httpx.QueryParams(request.content.decode())).get("sessionid")
        self.requests.append((request.method, path, sid))
        if path == "/" and request.method == "GET":
            if self.pool_full:
                return httpx.Response(302, headers={"location": "sorry.rsp"})
            self._next += 1
            return httpx.Response(302, headers={"location": f"login.rsp?sessionid={self._next:X}"})
        if path == "/getlogin.rsp":
            if self.login_error is not None:
                raise self.login_error
            if self.reject_login:
                return httpx.Response(302, headers={"location": "login.rsp"})
            if self.login_pool_full:
                return httpx.Response(302, headers={"location": "sorry.rsp"})
            self.valid.add(sid)
            return httpx.Response(302, headers={"location": f"v0.rsp?sessionid={sid}"})
        if path in ("/webfb.rsp", "/menue.rsp"):
            return httpx.Response(200, text="ok")
        if path == "/getcode.rsp":
            return httpx.Response(302, headers={"location": f"menue.rsp?sessionid={sid}&branchnr=1&level=0"})
        if path == "/leave.rsp":
            self.valid.discard(sid)
            return httpx.Response(302, headers={"location": "loggedout.rsp"})
        # Any view page: served only to a live session.
        if sid in self.valid:
            return httpx.Response(200, text="page")
        return httpx.Response(302, headers={"location": "enter.rsp"})

    def count(self, method, path):
        return sum(1 for m, p, _ in self.requests if (m, p) == (method, path))


def _manager(hpm: MockHPM) -> SessionManager:
    sm = SessionManager()
    sm._client = httpx.AsyncClient(transport=httpx.MockTransport(hpm.handler), follow_redirects=False)
    return sm


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(session_mod.time, "monotonic", c)
    return c


URL = "http://hpm.invalid/v21.rsp"


# --- releasing a half-established session --------------------------------------

@pytest.mark.parametrize(
    "hpm",
    [MockHPM(login_error=httpx.ReadTimeout("slow")), MockHPM(reject_login=True), MockHPM(login_pool_full=True)],
    ids=["login-post-timeout", "login-rejected", "login-post-pool-full"],
)
def test_failed_login_releases_the_session_from_get_root(hpm):
    sm = _manager(hpm)
    with pytest.raises(StartupError):
        asyncio.run(sm.login())
    issued = next(sid for m, p, sid in hpm.requests if p == "/getlogin.rsp")
    assert ("GET", "/leave.rsp", issued) in hpm.requests
    assert sm._session_id == ""


# --- full pool -----------------------------------------------------------------

def test_pool_full_at_login_raises_pool_full_error():
    sm = _manager(MockHPM(pool_full=True))
    with pytest.raises(SessionPoolFullError):
        asyncio.run(sm.login())


def test_pool_full_on_reauth_is_503_and_not_a_breaker_failure(clock):
    hpm = MockHPM(pool_full=True)
    sm = _manager(hpm)
    sm._session_id = "DEAD"  # a session the controller has dropped
    with pytest.raises(HTTPException) as exc:
        asyncio.run(sm.request("GET", URL))
    assert exc.value.status_code == 503
    assert exc.value.detail.startswith("HPM session pool full")
    assert sm._consecutive_failures == 0


def test_concurrent_requests_make_one_login_attempt_per_window(clock):
    hpm = MockHPM(pool_full=True)
    sm = _manager(hpm)
    sm._session_id = "DEAD"

    async def burst():
        return await asyncio.gather(*(sm.request("GET", URL) for _ in range(6)), return_exceptions=True)

    results = asyncio.run(burst())
    assert all(isinstance(r, HTTPException) and r.status_code == 503 for r in results)
    assert hpm.count("GET", "/") == 1

    # Still inside the window: no device contact at all.
    sent = len(hpm.requests)
    clock.now += 30
    results = asyncio.run(burst())
    assert all(isinstance(r, HTTPException) and r.status_code == 503 for r in results)
    assert len(hpm.requests) == sent

    # The slot frees; after the window the next request logs in and succeeds.
    hpm.pool_full = False
    clock.now += 31
    response = asyncio.run(sm.request("GET", URL))
    assert response.status_code == 200
    assert hpm.count("GET", "/") == 2
    assert sm._login_blocked_until == 0.0


# --- no request without a session ----------------------------------------------

def test_no_device_request_with_an_empty_session_id(clock):
    hpm = MockHPM()
    sm = _manager(hpm)  # holds no session, as after a failed login
    response = asyncio.run(sm.request("GET", URL))
    assert response.status_code == 200
    assert hpm.requests[0][:2] == ("GET", "/")
    assert not any(sid == "" for _, p, sid in hpm.requests if p not in ("/",))


def test_no_session_and_inside_the_window_sends_nothing(clock):
    hpm = MockHPM(pool_full=True)
    sm = _manager(hpm)
    with pytest.raises(HTTPException):
        asyncio.run(sm.request("GET", URL))
    sent = len(hpm.requests)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(sm.request("GET", URL))
    assert exc.value.status_code == 503
    assert len(hpm.requests) == sent


def test_redirect_to_sorry_on_a_request_is_treated_as_expiry(clock):
    sm = _manager(MockHPM())
    assert sm._is_session_expired(httpx.Response(302, headers={"location": "sorry.rsp"}))


# --- startup -------------------------------------------------------------------

def test_startup_tolerates_a_full_pool(monkeypatch):
    import app.main as main

    async def pool_full():
        raise SessionPoolFullError("HPM session pool full")

    async def close():
        pass

    monkeypatch.setattr(main.session_manager, "login", pool_full)
    monkeypatch.setattr(main.session_manager, "close", close)

    async def run():
        async with main.lifespan(FastAPI()):
            pass

    asyncio.run(run())  # does not raise


def test_startup_still_fails_on_bad_credentials(monkeypatch):
    import app.main as main

    async def rejected():
        raise StartupError("Login failed: invalid credentials")

    monkeypatch.setattr(main.session_manager, "login", rejected)

    async def run():
        async with main.lifespan(FastAPI()):
            pass

    with pytest.raises(StartupError):
        asyncio.run(run())
