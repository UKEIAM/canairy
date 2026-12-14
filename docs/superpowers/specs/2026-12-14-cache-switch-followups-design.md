# Cache switch follow-ups: design

Approved by the user in conversation on 2026-12-14 (small change; BY docs explicitly left out).
These are the minors deferred by the final review of the cache switch (`2026-12-14-cache-switch-design.md`).

## Intent

The API probe relies on `cache=False` ignoring any cache on disk and still being rate limited.
The guarantees must be pinned by tests, and the docs must say how to bypass the cache.

## Goals / non-goals

- Goal: tests for (a) a `cache=False` client ignores a cache warmed by a default client, (b) the limiter records calls under `cache=False`.
- Goal: tests no longer share the real per-host limiter (autouse reset in `tests/conftest.py`).
- Goal: `build_client` docstring no longer claims it always caches.
- Goal: `docs/apis/{hb,hh,uba,ni}.md` point from their caching line to `cache=False`.
- Non-goals: BY docs (heuristic freshness section), MV and NRW docs (never cached), any behaviour change.

## Approaches

Only one sensible way: the changes are independent, test-only or text-only, and the code under test is already correct (checked by the final reviewer).

## Design

1. `tests/test_http.py`: `test_cache_off_ignores_cache_warmed_by_default_client` (default client, then `cache=False`, same URL → 2 server calls); `test_cache_off_still_rate_limited` (two calls → `limiter_for("example.org")._stamps` has 2 entries).
2. `tests/conftest.py`: autouse fixture resetting `_http._LIMITERS`; remove the duplicate `monkeypatch.setattr(_http, "_LIMITERS", {})` from the `clock` fixture in `tests/test_http.py`.
3. `src/canairy/_http.py`: first line of the `build_client` docstring.
4. Docs: one sentence each, linking to the "Disabling the cache" section of `docs/http.md`.
