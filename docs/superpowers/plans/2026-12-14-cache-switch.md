# Cache Switch Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every canairy client accepts `cache: bool = True`; `cache=False` bypasses the response cache and asks intermediaries for fresh data.

**Architecture:** `build_client` in `canairy/_http.py` omits `CacheTransport` when `cache=False` and sets a `Cache-Control: no-cache` default header. Each client constructor forwards the keyword. Everything else (limiter, retries) is untouched.

**Tech Stack:** Python, `httpx2`, `hishel`, `pytest` (offline), `ruff`, `mypy`.

**Spec:** `docs/superpowers/specs/2026-12-14-cache-switch-design.md`. This is prerequisite P1 of `/projects/canairy-api-probe/docs/superpowers/plans/2026-12-14-collector.md`.

## Global Constraints

- Default behaviour unchanged: `cache=True`, `CacheTransport(rfc=True)` on top of the stack.
- `cache` is keyword-only everywhere: `def __init__(self, *, cache: bool = True) -> None`.
- With `cache=False`: no `CacheTransport`, nothing written to `.cache/hishel/`, header `Cache-Control: no-cache` on every request.
- Supported Python 3.12-3.15; mypy checks 3.12.
- Commit trailer: `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.
- Tests are offline; list new test files in the offline set in `CLAUDE.md` ("Tests in … are offline").

## Review Focus

1. `cache=False` twice in the same directory, then a default client: the default client must not see responses from the `cache=False` ones (tested in Task 1: nothing stored).
2. A server response with `Cache-Control: max-age=300`: with `cache=False` a repeat call still reaches the server (Task 1).
3. Rate limit and retries still apply with `cache=False` (Task 1: retry on `RemoteProtocolError` through the cache-less stack).
4. Positional use `HHClient(False)` must fail with `TypeError`, not silently set something (Task 2).
5. Subclass inheritance: `HHClient`/`BEClient` accept the keyword without their own `__init__` (Task 2).

---

### Task 1: `build_client(cache=...)`

**Files:**
- Modify: `src/canairy/_http.py` (`build_client`, module docstring)
- Test: `tests/test_http.py`

**Interfaces:**
- Produces: `build_client(retry_statuses: frozenset[int] = frozenset(), *, cache: bool = True) -> httpx2.Client`.

- [ ] **Step 1: Write failing tests** in `tests/test_http.py`. A fixture `served` monkeypatches `_http.httpx2.HTTPTransport` with a callable returning an `httpx2.MockTransport` that counts requests, records headers and answers 200 with `Cache-Control: max-age=300`; also `monkeypatch.chdir(tmp_path)`. Tests:
  - `test_cache_on_serves_repeat_from_cache`: `build_client()`, two GETs of the same URL → server count 1; no `Cache-Control` request header seen.
  - `test_cache_off_hits_server_every_time`: `build_client(cache=False)`, two GETs → count 2.
  - `test_cache_off_sends_no_cache_header`: every recorded request has `cache-control == "no-cache"`.
  - `test_cache_off_writes_no_cache_files`: after a request, `tmp_path / ".cache"` does not exist.
  - `test_cache_off_keeps_retries`: server raises `httpx2.RemoteProtocolError` once, then answers; `build_client(cache=False).get(...)` returns 200 (the autouse `clock` fixture makes the backoff instant).
- [ ] **Step 2: Run** `uv run pytest tests/test_http.py -k cache -v`; expected FAIL (`unexpected keyword argument 'cache'`).
- [ ] **Step 3: Implement** the signature above in `src/canairy/_http.py`: `cache=False` uses `build_transport(httpx2.HTTPTransport(), retry_statuses)` directly and passes `headers={"Cache-Control": "no-cache"}` to `httpx2.Client`; `cache=True` is today's code. Update the module docstring to mention the cache-less stack and the docstring of `build_client` (why the header; servers are not guaranteed to honor it).
- [ ] **Step 4: Run** `uv run pytest tests/test_http.py -v`; expected all PASS.
- [ ] **Step 5: Commit** `feat(http): add cache switch to build_client`.

### Task 2: Forward `cache` in every client

**Files:**
- Modify: `src/canairy/_luftmessnetz/_client.py:44`, `src/canairy/uba/_client.py:21`, `src/canairy/nrw/_client.py:54`, `src/canairy/ni/_client.py:19`, `src/canairy/hb/_client.py:69`, `src/canairy/by/_client.py:32`, `src/canairy/mv/_client.py:43`
- Test: `tests/test_cache_switch.py` (new)

**Interfaces:**
- Consumes: `build_client(..., *, cache: bool)` (Task 1).
- Produces: `__init__(self, *, cache: bool = True) -> None` on `LuftmessnetzClient` (inherited by `HHClient`, `BEClient`), `UBAClient`, `NRWClient`, `NIClient`, `HBClient`, `BYClient`, `MVClient`. `UBAClient` keeps passing `UBA_RETRY_STATUSES`.

- [ ] **Step 1: Write failing tests** in `tests/test_cache_switch.py`, parametrized over the eight client classes (`ids` = class names), using the same recording `HTTPTransport` fixture as Task 1 (copy the small fixture; a shared `conftest.py` is not needed for two files, or move it to `tests/conftest.py` if you prefer, keeping `test_http.py` passing):
  - `test_cache_false_reaches_server_every_time`: `cls(cache=False)._client.get("https://example.org/x")` twice → count 2, header `Cache-Control: no-cache` present.
  - `test_default_is_cached`: `cls()._client.get(...)` twice → count 1.
  - `test_cache_is_keyword_only`: `cls(False)` raises `TypeError`.
- [ ] **Step 2: Run** `uv run pytest tests/test_cache_switch.py -v`; expected FAIL.
- [ ] **Step 3: Implement** the constructor change in each file listed; pass `cache=cache` to `build_client`. HH/BE need no change of their own.
- [ ] **Step 4: Run** `uv run pytest tests/test_cache_switch.py tests/test_http.py -v` → PASS, then `uv run ruff check src tests` and `uv run mypy src` → clean.
- [ ] **Step 5: Commit** `feat: add cache keyword to all clients`.

### Task 3: Documentation and full check

**Files:**
- Modify: `docs/http.md` (new "Disabling the cache" section after "Caching"), `README.md` ("Caching" bullet under "Good to know", ~line 319), `CLAUDE.md` (the `build_client` paragraph ~line 42 and the offline-test list in "Commands"/test paragraph: add `tests/test_cache_switch.py`).

- [ ] **Step 1: Write the docs.** `docs/http.md`: `HHClient(cache=False)` example; what changes (no `CacheTransport`, no `.cache/` writes, `Cache-Control: no-cache` sent, every call counts against the 120/min budget); caveat that servers/proxies are not verified to honor the header. README bullet: one sentence plus the example. `CLAUDE.md`: stack without the cache when `cache=False`, header, keyword on every client.
- [ ] **Step 2: Run** `uv run --group docs zensical build --strict`; expected: builds without broken links.
- [ ] **Step 3: Run the offline suite** from `CLAUDE.md` (the `--ignore` command); expected all PASS, plus ruff and mypy clean.
- [ ] **Step 4: Commit** `docs: describe the cache keyword`.
