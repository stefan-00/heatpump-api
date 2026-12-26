## Context

See proposal.md. `SessionManager.request` re-authenticates when a response redirects to `login.rsp`/`enter.rsp`, under `_lock`, once per session generation. A failed `login()` leaves `_session_id` empty and the generation unchanged, so every waiter on `_lock` retries the login, and later requests go out with `sessionid=` (empty), get a redirect the expiry check does not recognise, and reach the parsers as a 302 body.

## Decisions

**A dedicated `SessionPoolFullError(StartupError)`.** Subclassing keeps every existing `except StartupError` correct, while `request()` and the lifespan can single it out: 503 with a clear detail instead of 502, no breaker failure, and a non-fatal startup.

**Pacing lives in `request()`, keyed on `_login_blocked_until`.** Set to now + 60 s on any failed login (pool full, rejected, or unreachable) and cleared on success. Inside `_lock`, a request that would log in first checks the window and raises the 503 without touching the device. Checking under the lock is what collapses the concurrent waiters to one attempt. *Alternative:* pacing only the pool-full case. Rejected: a failing login for any reason should not be retried several times per poll either. The circuit breaker still governs transport failures.

**Log in before sending when no session is held.** `request()` treats an empty `_session_id` like an expired session and goes through the same locked, paced path before the first send. This removes the empty-`sessionid` requests and the misleading parse error.

**`sorry.rsp` in `_is_session_expired`.** A request with a live session never redirects there; if one does, treating it as expiry routes it into the paced login path, which then reports the full pool.

**Release a half-established session inside `login()`.** Everything after `GET /` handed out a `sessionid` and before it is stored runs in a `try`; on failure `_logout_quietly(session_id)` runs before re-raising.

## Risks / Trade-offs

- [60 s of fail-fast after any failed login] → Matches HA's poll rhythm; a slot that frees is picked up within a minute, against ~75 minutes for the timeout itself.
- [Starting without a session hides a pool-full boot] → It is logged at WARNING, and every status request returns the 503 detail until it clears.
