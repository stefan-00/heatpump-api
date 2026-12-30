## MODIFIED Requirements

### Requirement: Release the session on shutdown and before re-authentication
The service SHALL release its session by sending `GET /leave.rsp?sessionid=SID` (a) on shutdown and (b) before establishing a new session during re-authentication. Logout SHALL be best-effort: a failed `/leave.rsp` request SHALL be logged and ignored, and SHALL never prevent shutdown or re-authentication from proceeding.

#### Scenario: Session released on shutdown
- **WHEN** the service shuts down while holding an active session
- **THEN** it sends `GET /leave.rsp?sessionid=SID` for that session before closing the HTTP client, and the device frees the corresponding session slot

#### Scenario: Re-authentication releases the prior session
- **WHEN** the service re-authenticates while still holding a (possibly stale) `sessionid`
- **THEN** it first logs that session out via `/leave.rsp`, clears the stored id, and then performs the two-step login, so re-authentication does not strand a slot

#### Scenario: Logout failure does not block shutdown or re-auth
- **WHEN** the `/leave.rsp` request itself fails (e.g. the device is unreachable)
- **THEN** the service logs a warning and proceeds with shutdown or re-authentication regardless

## ADDED Requirements

### Requirement: Release a half-established session when login fails
The service SHALL send `GET /leave.rsp` for a `sessionid` obtained from `GET /` whose login then fails, before reporting the failure.

The pool holds about two sessions. An unreleased one keeps its slot until a ~75-minute idle timeout (observed 2026-12-26), or indefinitely while in use, as with a web-UI tab reloading every 10 s.

#### Scenario: Failed login releases the half-established session
- **WHEN** `GET /` returns a `sessionid` but the `POST /getlogin.rsp` that follows fails, by a transport error or a rejection
- **THEN** the service sends `GET /leave.rsp` for that `sessionid` before reporting the failure

### Requirement: Recognise a full session pool
The service SHALL treat a `GET /` that redirects to `sorry.rsp` as a full session pool and fail the request with HTTP 503 and a detail beginning `HPM session pool full`. A full pool SHALL NOT count as a transport failure toward the circuit breaker.

#### Scenario: Pool full during re-authentication
- **WHEN** a request needs a session and `GET /` redirects to `sorry.rsp`
- **THEN** the request fails with 503 and a detail beginning `HPM session pool full`, and the circuit breaker's failure count is unchanged

### Requirement: Pace login attempts after a failure
The service SHALL make at most one login attempt per 60 seconds after a failed one. A request that needs a session within that window SHALL fail with the same 503 without contacting the device.

#### Scenario: Concurrent requests during a full pool
- **WHEN** a login has just failed because the pool is full and six concurrent status requests need a session
- **THEN** the device receives no further `GET /` until 60 seconds after the failed attempt, and each request fails with 503

#### Scenario: Pacing ends on success
- **WHEN** a login attempt after the 60-second window succeeds
- **THEN** later failures start a new window, and requests proceed normally in between

### Requirement: Never send a request without a session
The service SHALL NOT send a device request with an empty `sessionid`. When it holds no session, it SHALL log in first, subject to the pacing above.

#### Scenario: No session held
- **WHEN** a request arrives after a failed login left the service without a session
- **THEN** the service attempts a login (if outside the pacing window) before sending the request, or fails with 503 without sending it

### Requirement: Start without a session when the pool is full
The service SHALL start and serve requests when the session pool is full at startup, logging a warning, and SHALL log in on the first request that needs a session. Invalid credentials SHALL still stop startup.

#### Scenario: Pool full at startup
- **WHEN** the add-on starts and `GET /` redirects to `sorry.rsp`
- **THEN** the service starts, status requests fail with 503 until a slot frees, and the first request after that logs in and succeeds
