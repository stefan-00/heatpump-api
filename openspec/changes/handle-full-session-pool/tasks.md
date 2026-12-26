## 1. Session handling

- [x] 1.1 Release the `sessionid` from `GET /` when the login POST fails (transport error or rejection). Verify with a test against a mock device: `leave.rsp` is requested for that id before the error surfaces.
- [x] 1.2 Add `SessionPoolFullError(StartupError)`, raised when `GET /` redirects to `sorry.rsp`; `request()` turns it into 503 `HPM session pool full …` without a breaker failure. Verify with a test.
- [x] 1.3 Pace logins: after a failed login, no `GET /` for 60 s; requests in between fail with 503 without device traffic. Verify six concurrent requests produce one `GET /`, and that a success clears the window.
- [x] 1.4 Never send with an empty `sessionid`: log in first (paced). Treat a redirect to `sorry.rsp` as expiry. Verify with a test that the first device request after a failed login is `GET /`, not a page with `sessionid=`.
- [x] 1.5 Let the add-on start when the pool is full (warning, no session), still failing on invalid credentials. Verify with a lifespan test.

## 2. Docs

- [x] 2.1 `CLAUDE.md`: the ~75-minute idle timeout, the 10 s self-reload of every HPM page, restarts stranding slots, and how to use the web UI alongside the add-on.
- [x] 2.2 `docs/ha-integration.md`: a short troubleshooting entry for "no sessions available" aimed at the person using the web UI.

## 3. Release

- [x] 3.1 Bump the add-on version, update it in HA, and confirm the status API is healthy. (2026-12-26: 0.1.17 started at 19:25:53 with the pool full, returned the 503, tried `GET /` at 19:26:53 and 19:27:57 and logged in at 19:27:58.)
