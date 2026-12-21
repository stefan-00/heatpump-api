## Context

See proposal.md for why. The status poll fetches six view pages concurrently under `_device_lock`. Setpoint reads and writes reach WEB-RC pages by walking `menue.rsp` from the root by label (`_webrc_navigate`), verifying the landed page's title row, under the same lock. The device keeps one navigation position per session, and `execset` addresses parameters relative to it.

Probed on 2026-12-21:

- The v21 view page uses parameter paths `6.6.1`–`6.6.24` with gaps at `.8`, `.9`, `.12`, `.15` and `.18`. `vinfo.rsp` resolves by path, not id (`90:6.6.4` returned `setpointHC`, id 109), and returns an empty page for each gap, at basic and at level-3 access alike.
- The WEB-RC page `2.2.1.4.x` (`heatp.1 status`) lists the values as rows, each an `info.rsp?branchnr=N&level=4` anchor with text `LABEL   value`: `opStatus`, `trouble`, `source`, `busStat`, `troubInd`, `opStatCode`, `trbStatCode`, then the same `OP-*` / `Stat-*` flags as v21.
- `trouble` there and v21 id 88 (`6.6.2`, `vinfo` label `trouble`) are the same value.

## Goals / Non-Goals

**Goals:** sample the four codes at the status poll's rate (HA polls every 30 s) so that a 1–2 minute protective stop is caught.

**Non-Goals:** decoding the codes into meanings. There is no table for `opStatCode`/`trbStatCode` in the HPM manual or the Aquarea service manual we hold; the raw values are recorded first and interpreted once a stop has been observed.

## Decisions

**Navigate in the status poll, inside the existing lock hold.** The page is only reachable by navigation. Running the walk after the view-page `gather`, still inside `async with _device_lock`, means it can never interleave with a setpoint operation, which holds the same lock from its first navigation to its last read-back. A write that runs later re-walks from root and re-verifies its own page, so the position the status walk leaves behind cannot misdirect it. *Alternative:* a separate endpoint polled by HA on its own schedule. Rejected: it adds a second polling path and resource in HA for no safety gain, and the values belong in the status snapshot next to frequency and defrost so that they line up in InfluxDB.

**Reuse `_webrc_navigate` and `page_matches`.** Adding an `hp1` marker (`heatp.1`) and a `status` page marker gives the same title verification the setpoint pages have. The HC titles contain `heatcirc`, so no circuit page can match. The navigation requests keep `retry_on_expiry=False`; a session expiry mid-walk raises `SessionExpiredError`, and the status poll treats that, like any `HTTPException` or `httpx.RequestError` from the walk, as "values unavailable this time" rather than retrying. The view-page fetches that run first already re-login when needed.

**Parse by label, not row position.** Each row's text is split into its first token (the label) and the rest (the value). Rows are found by label, so a firmware that inserts a row does not shift values into the wrong field.

**Do not add `trouble`.** It is `operating_state` already; a second field with the same value would only split its history.

## Risks / Trade-offs

- [Five more device requests per poll] → They are GETs of menu pages, ~0.1 s each, serialised; the setpoint reads already make five such walks a minute. The poll rate stays HA's 30 s.
- [The walk changes the session's navigation position] → Nothing relies on a position persisting between operations: every WEB-RC operation walks from root and verifies its page under the lock.
- [The values may not change at a protective stop] → Then the change has still recorded that negative result; see the Done-when note in tasks.md for how to check.

## Migration Plan

Bump the add-on version, update it from HA, insert the five entities into the live `/config/packages/heatpump.yaml` (the live file has entities this repo's copy lacks, so it is edited in place, not replaced), `ha core check`, restart HA Core. Rollback: revert the add-on version; the entities go `unavailable` and can be removed from the package.
