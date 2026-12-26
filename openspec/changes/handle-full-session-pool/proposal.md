## Why

On 2026-12-26 the add-on was locked out of the HPM twice, for 72 minutes and then again until the pool drained, while a browser tab with the HPM web UI was open and the controller was restarted several times. The HPM's session pool holds about two sessions. A restart kills every session but leaves its slot occupied until a ~75-minute idle timeout, and an open web-UI tab never idles because every HPM page reloads itself every 10 s. The add-on cannot prevent that, but it made it worse and hid it: a session handed out by `GET /` was stranded whenever the login POST after it failed, every concurrent request retried the login, and a full pool surfaced as the misleading "MS0 operating mode selector not found".

## What Changes

- A `sessionid` obtained from `GET /` is released with `leave.rsp` when the login that should use it fails.
- A `GET /` redirected to `sorry.rsp` is recognised as a full pool: the request fails with 503 and a detail that says so, and it does not count toward the circuit breaker.
- After a failed login, further login attempts wait 60 s; requests in between fail fast with the same 503 without contacting the device. This replaces up to three `GET /` per poll.
- No request is sent with an empty `sessionid`; the service logs in (subject to the same pacing) first.
- A full pool at startup no longer stops the add-on from starting: it starts without a session and logs in on the first request.
- The spec's "no idle expiry observed" is corrected, and `CLAUDE.md` / `docs/ha-integration.md` describe the ~75-minute timeout, the 10 s page refresh, and how to use the web UI alongside the add-on.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `session-management`: login failure releases a half-established session; a full pool is recognised, reported and paced; startup tolerates a full pool; the session-lifetime facts are corrected.

## Impact

- **Code**: `app/session.py`, `app/main.py`; new `tests/test_session.py`.
- **API**: a full pool now gives 503 `HPM session pool full …` instead of 502 with a parse error. No other response changes.
- **Device traffic**: at most one `GET /` per 60 s while the pool is full, instead of up to three per poll.
- **Docs**: `CLAUDE.md`, `docs/ha-integration.md`.
