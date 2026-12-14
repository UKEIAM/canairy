# Cache switch: design

Approved by the user in conversation on 2026-12-14 (short design, small change).

## Intent

The API probe (`/projects/canairy-api-probe`, plan `docs/superpowers/plans/2026-12-14-collector.md`,
prerequisite P1) polls every network every 15 minutes and stores each value with the time it
first appeared. It must always see the latest data; a cached response would distort the
first-seen times. canairy needs a way to turn caching off.

## Goals / non-goals / anti-goals

- Goal: every client takes a keyword `cache: bool = True`; `cache=False` means every call reaches the server.
- Non-goal: per-call control, cache expiry settings, a custom cache location.
- Non-goal: changing rate limiting or retries.
- Anti-goal: any change to default behaviour; writing to `.cache/hishel/` when `cache=False`.

## Constraints

- Rate limiter sits below the cache, so with `cache=False` every call spends budget (intended).
- Keep `rfc=True` on `CacheTransport` when the cache is on.
- Python 3.12-3.15, offline tests only (no live API needed).

## Approaches

1. **Leave out `CacheTransport` when `cache=False`** (chosen): simplest, nothing touches the
   cache database, stack stays one line shorter.
2. Keep `CacheTransport` but force revalidation or `no-store`: still opens the database, depends on hishel semantics. Rejected.

## Design

- `build_client(retry_statuses=frozenset(), *, cache: bool = True)`. With `cache=False` the
  stack is `Client → RetryTransport → RateLimitTransport → HTTPTransport` and the client sends
  `Cache-Control: no-cache` on every request, asking proxies and CDNs to revalidate. Whether
  every server honors it is unverified; this is documented, not guaranteed.
- Every client gets `__init__(self, *, cache: bool = True)`: `HHClient`/`BEClient` through the shared
  `LuftmessnetzClient`, plus `UBAClient`, `NRWClient`, `NIClient`, `HBClient`, `BYClient`, `MVClient`.
- Docs: new "Disabling the cache" section in `docs/http.md`; README "Caching" bullet; CLAUDE.md architecture paragraph.

## Left to the builder

Wording of docs; test helper layout.
