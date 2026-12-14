# Cache Switch Follow-ups Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Pin the two guarantees the API probe depends on with tests, isolate the limiter in tests, fix the stale `build_client` docstring, and point the per-API docs to `cache=False`.

**Architecture:** Test and text changes only; no behaviour change in `canairy`.

**Tech Stack:** `pytest`, `httpx2`, Zensical docs.

**Spec:** `docs/superpowers/specs/2026-12-14-cache-switch-followups-design.md`

## Global Constraints

- No behaviour change: only the first docstring line of `build_client` changes in `src/`.
- BY, MV and NRW API docs stay untouched.
- Docs link target: the "Disabling the cache" section of `docs/http.md` (`../http.md#disabling-the-cache` from `docs/apis/`); `zensical build --strict` must pass.
- Commit trailer: `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.

## Review Focus

1. The new tests must fail if `CacheTransport` were put back in the `cache=False` stack (the warmed-cache test does; verify by temporarily mutating `build_client`, then reverting).
2. Resetting `_LIMITERS` for every test must not hide a limiter test that relies on state across calls inside one test (`test_http.py` limiter tests still pass).

---

### Task 1: Tests, limiter isolation, docstring

**Files:**
- Modify: `tests/conftest.py`, `tests/test_http.py` (the `clock` fixture and the cache-switch section), `src/canairy/_http.py` (docstring of `build_client`)

**Interfaces:**
- Consumes: `serve` fixture (`tests/conftest.py`), `_http.build_client(*, cache)`, `_http.limiter_for(host)` (its `_stamps` deque).
- Produces: autouse fixture `reset_limiters` in `tests/conftest.py`.

- [ ] **Step 1: Write the failing tests** in `tests/test_http.py`:
  - `test_cache_off_ignores_cache_warmed_by_default_client(serve)`: `calls = serve()`; `build_client().get(URL)` twice (second served from cache, `len(calls) == 1`), then `build_client(cache=False).get(URL)`; assert `len(calls) == 2`.
  - `test_cache_off_still_rate_limited(serve)`: two `build_client(cache=False).get(URL)` calls; assert `len(limiter_for("example.org")._stamps) == 2`.
- [ ] **Step 2: Run** `uv run pytest tests/test_http.py -k "warmed or still_rate" -v`; expected PASS for both, since the code is already correct. Then prove they can fail: temporarily wrap the `cache=False` return in `build_client` with `CacheTransport(next_transport=transport, rfc=True)`; expected the warmed-cache test FAILS (`assert 1 == 2`) and the rate-limit test still passes (it guards the limiter, not the cache). Revert the mutation (`git diff src/` must be empty).
- [ ] **Step 3: Isolate the limiter.** Add autouse fixture `reset_limiters(monkeypatch)` to `tests/conftest.py` that sets `_http._LIMITERS` to `{}`; delete the `monkeypatch.setattr(_http, "_LIMITERS", {})` line from the `clock` fixture in `tests/test_http.py`. In `src/canairy/_http.py` change the first line of the `build_client` docstring to `Build a rate-limited, retrying client that caches by default.`
- [ ] **Step 4: Run** `uv run pytest tests/test_http.py tests/test_cache_switch.py -q` → all PASS; then `uv run ruff check src tests` and `uv run mypy src` → clean.
- [ ] **Step 5: Commit** `test: pin cache=False guarantees and isolate the limiter`.

### Task 2: Per-API docs

**Files:**
- Modify: `docs/apis/hb.md:80`, `docs/apis/hh.md:122-123`, `docs/apis/uba.md:170-171`, `docs/apis/ni.md:90-91`

- [ ] **Step 1: Edit** each caching sentence to end with a pointer, wording yours, same sentence shape in all four, linking `../http.md#disabling-the-cache`: e.g. "Pass `cache=False` to the client to always fetch fresh data (see [Disabling the cache](../http.md#disabling-the-cache))." HB, HH and NI keep their existing facts; UBA keeps "3 hours".
- [ ] **Step 2: Run** `uv run --group docs zensical build --strict`; expected "No issues found". `git diff --stat` shows only those four files plus nothing under `docs/apis/{by,mv,nrw,be}.md`.
- [ ] **Step 3: Run the offline suite** from `CLAUDE.md`; expected all PASS.
- [ ] **Step 4: Commit** `docs: point the cache notes of HB, HH, UBA and NI to cache=False`.
