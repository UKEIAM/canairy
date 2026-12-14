# EEA Client and Per-Host Rate Budgets Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add `canairy.eea.EEAClient` (file listing and conditional Parquet reads over the EEA downloads API) and per-host rate budgets in `canairy._http`.

**Architecture:** `EEAClient` keeps two internal HTTP clients built with `build_client`: one for the API host (honours `cache`), one for the blob host (never cached, retries 429/5xx). Parquet is parsed from bytes by `pyarrow`, an optional extra imported only when a body is parsed. `_http.limiter_for` reads a host-budget table; defaults stay at 120 calls / 60 s.

**Tech Stack:** Python 3.12-3.15, `httpx2`, `hishel`, `pydantic`, `pyarrow` (extra `eea`), `uv`, `pytest`, `ruff`, `mypy`.

**Spec:** `docs/superpowers/specs/2026-12-14-eea-client-design.md` (read it first; it holds the probing findings and the measured limits).

## Global Constraints

- Python 3.12-3.15; mypy checks 3.12 (`uv run mypy src`), `uv run ruff check src tests`; `uv.lock` committed and kept in sync.
- `pyarrow` is the optional extra `eea` (`canairy[eea]`) and also in the `dev` group; `import canairy.eea` and every metadata method work without it; the `ImportError` names the extra and is raised only when a response body is parsed (never on a 304).
- API host `https://eeadmz1-downloads-api-appservice.azurewebsites.net`; request body quirks `"cities": []`, `"source": "API"`, `"aggregationType": "hour"` are fixed defaults; the `email` field is never sent.
- Budgets (calls / 60 s): blob hosts `eeadmz1batchservice<NN>.blob.core.windows.net` **600**, all sharing one limiter; `hamburg.luftmessnetz.de`, `luftdaten.berlin.de`, `luftqualitaet.nrw.de` **300**; everything else (UBA, `bremen.luftmessnetz.de`, MV, BY, NI, the EEA API host) stays **120**.
- Blob client: retries 429 and 5xx (`UBA_RETRY_STATUSES`), `cache=False` always. API client: retries 429, 502, 503, 504 (not 500), honours `cache`. 304 is not an error; other 4xx raise `httpx2.HTTPStatusError`.
- Placeholder row: `Value == -999` and `Validity == -1`, returned with `is_placeholder=True` and `value=None`; `Decimal` becomes `float`.
- Datetime arguments: aware honoured, naive = Europe/Berlin; request bodies in UTC; returned datetimes aware with fixed offsets (`timezone(...)`) in the zone verified in Task 2.
- Result models carry the `EEA` prefix and are exported from `canairy.eea`; the request params model is internal.
- Update `CLAUDE.md` and the docs together with the code; `uv run --group docs zensical build --strict` must pass.

## Review Focus

1. `/ParquetFile/urls` answers with only the header line (no files): `get_file_urls` returns `[]`. (Task 3)
2. A file with only placeholder rows, or an empty time-range filter: no crash, `[]` where nothing is left. (Task 3)
3. A 304 without `ETag`/`Last-Modified` headers: the result carries the validators the caller passed in, not `None`. (Task 4)
4. Blob host answers 503 once, then 200: retried, rows returned; permanent 503: `HTTPStatusError`, no endless loop. (Task 4)
5. A `Value` of `NULL` (not -999): `value=None`, `is_placeholder=False`, no crash. (Task 3)

---

### Task 1: Per-host rate budgets

**Files:**
- Modify: `src/canairy/_http.py` (`limiter_for`, new table), `tests/test_http.py`, `docs/http.md` (section "Rate limiting"), `CLAUDE.md` (`RateLimitTransport` paragraph)

**Interfaces:**
- Produces: `HOST_BUDGETS: dict[str, tuple[int, int]]` (exact host → `(calls, period)`), `BLOB_HOST_PATTERN: re.Pattern[str]` (full match `eeadmz1batchservice\d+\.blob\.core\.windows\.net`), `limiter_for(host: str) -> RateLimiter` unchanged in signature: blob hosts all map to one shared limiter keyed `"eeadmz1batchservice*.blob.core.windows.net"` with 600 calls. `CALLS`, `PERIOD` stay 120 / 60 and are the default. `_LIMITERS` stays the module dict (tests reset it).

- [ ] **Step 1: Write failing tests** in `tests/test_http.py`: `test_limiter_for_blob_hosts_share_one_limiter_with_600_calls` (`eeadmz1batchservice02…` and `…03…` give the same object, `.calls == 600`, `.period == 60`); `test_limiter_for_raised_hosts` (`hamburg.luftmessnetz.de`, `luftdaten.berlin.de`, `luftqualitaet.nrw.de` → 300); `test_limiter_for_other_hosts_keep_default` (`luftdaten.umweltbundesamt.de`, `bremen.luftmessnetz.de`, `eeadmz1-downloads-api-appservice.azurewebsites.net`, `example.org` → `CALLS`/`PERIOD`); `test_raised_limiter_allows_300_calls_before_sleeping` (FakeTime: 300 `acquire()` calls sleep nothing, the 301st sleeps).
- [ ] **Step 2: Run** `uv run pytest tests/test_http.py -k limiter`; expected FAIL.
- [ ] **Step 3: Implement** the table and the lookup in `limiter_for`; the table's comment cites the measurement date (2026-12-14) and that UBA answered 429 near 160 requests/min and is therefore left at 120.
- [ ] **Step 4: Run** `uv run pytest tests/test_http.py tests/test_cache_switch.py`; expected PASS.
- [ ] **Step 5: Docs:** in `docs/http.md` replace the single-limit sentence by the default plus a table of the raised hosts; adjust the CLAUDE.md `RateLimitTransport` paragraph (default 120, table of exceptions, one shared bucket for blob hosts). **Commit** (`feat: per-host rate budgets`).

### Task 2: Probe the open points (live, nothing committed except notes)

**Files:**
- Create: `docs/apis/eea.md` (draft: findings only; usage is added in Task 5). Probe scripts stay in the scratchpad.

**Interfaces:**
- Produces, for Tasks 3 and 4, written into `docs/apis/eea.md`: `EEA_UTC_OFFSET_HOURS` (verified offset of `Start`/`End`/`ResultTime`, expected 1), the file-name regex that matches all listed files, the observed `Validity`/`Verification` values, and whether `dateTimeStart`/`dateTimeEnd` filter the file list.

- [ ] **Step 1: Time zone.** For 3 stations present in both EEA (dataset 1) and UBA (`UBAClient.get_measures` with `cache=False`, hourly NO2 or PM10, a past full week), compare values per interval for shifts of -2…+2 h and pick the offset with the best correlation (as `docs/apis/mv.md` did for MV). Also check `ResultTime` against the blob's `Last-Modified`. If no shift is clearly best, **stop and ask the user**.
- [ ] **Step 2: Station codes.** Check whether the EEA station codes (`DEBB032`) equal UBA's `code` for those stations; record the finding.
- [ ] **Step 3: Listing.** For `NO2` in DE: list with a one-day window, a one-year window and no dates; compare the counts and whether stations without recent data drop out. Check that the regex `^SPO\.(?P<country>[A-Z]{2})_(?P<station>.+)_(?P<pollutant>.+)_dataGroup(?P<group>\d+)\.parquet$` (or the corrected one) matches every file name for all seven pollutants (`PM2.5` has a dot).
- [ ] **Step 4: Values.** List the distinct `Validity`/`Verification` values over ~20 files per pollutant and write their EEA meanings next to them; check `DownloadSummary.size`'s unit against the real sizes.
- [ ] **Step 5: Commit** the findings (`docs: EEA API findings`). Requests at 1-2/s at most.

### Task 3: Extra, models and parsers

**Files:**
- Modify: `pyproject.toml` (extra `eea = ["pyarrow>=26"]`, `pyarrow` in the `dev` group; add EEA to the description string), `uv.lock`
- Create: `src/canairy/eea/__init__.py`, `src/canairy/eea/_models.py`, `tests/eea/test_eea_models.py`

**Interfaces:**
- Produces in `_models.py`:
  - `EEA_TZ: timezone` = `timezone(timedelta(hours=EEA_UTC_OFFSET_HOURS))` from Task 2.
  - `ParquetDownloadParams(BaseModel)`: `countries: list[str]`, `cities: list[str] = []`, `pollutants: list[str]`, `dataset: int`, `source: str = "API"`, `aggregationType: str = "hour"`, `dateTimeStart: datetime | None = None`, `dateTimeEnd: datetime | None = None`; `dump() -> dict[str, Any]` = `model_dump(mode="json", exclude_none=True)` with datetimes as UTC `…Z`.
  - `EEACountry(country_code: str, country_name: str)`, `EEAPollutant(notation: str, id: str, pk: int, code: int | None)`, `EEASummary(number_files: int, size: int)`, `EEAFileRef(url: str, country: str, station: str, pollutant: str, data_group: int)`.
  - `EEAObservation(start: datetime, end: datetime, value: float | None, unit: str | None, validity: int, verification: int, result_time: datetime, data_capture: float | None, is_placeholder: bool)`; `start`/`end`/`result_time` aware in `EEA_TZ`.
  - `EEAFileResult(modified: bool, etag: str | None, last_modified: str | None, observations: list[EEAObservation])`.
  - `parse_file_urls(text: str) -> list[EEAFileRef]` (BOM, header line, blank lines, CRLF tolerated); `parse_parquet(content: bytes, start: datetime | None, end: datetime | None) -> list[EEAObservation]` (lazy `import pyarrow.parquet`, `ImportError("canairy.eea needs pyarrow: pip install 'canairy[eea]'")`; keeps rows with `start <= row.start` and `row.end <= end`, i.e. whole intervals inside the range; rows oldest first as in the file).

- [ ] **Step 1: Write failing tests** (`tests/eea/test_eea_models.py`; the Parquet fixture is built in the test with `pyarrow` and the real column names/types): `test_params_dump_has_quirks_and_no_email` (`cities == []`, `source == "API"`, `aggregationType == "hour"`, `"email" not in dump`, datetimes end in `Z`); `test_parse_file_urls_with_bom_and_crlf` (the real URL `…/DE/SPO.DE_DEBB021_NO2_dataGroup1.parquet` → `station == "DEBB021"`, `pollutant == "NO2"`, `data_group == 1`; `PM2.5` file → `pollutant == "PM2.5"`); `test_parse_file_urls_header_only_is_empty`; `test_placeholder_row_is_marked` (`-999`/`-1` → `is_placeholder`, `value is None`); `test_null_value_is_not_placeholder` (`Value` NULL, `Validity 1` → `value is None`, `is_placeholder is False`); `test_decimal_becomes_float`; `test_range_filter_keeps_whole_intervals_only`; `test_range_filter_naive_start_is_berlin` (a naive `start` across a DST change matches the same instant as the aware equivalent); `test_empty_range_returns_empty_list`; `test_missing_pyarrow_raises_import_error_naming_the_extra` (monkeypatch `sys.modules["pyarrow"]=None`, `"pyarrow.parquet"` likewise).
- [ ] **Step 2: Run** `uv run pytest tests/eea`; expected FAIL.
- [ ] **Step 3: Implement.** `uv lock` and `uv sync` after the `pyproject.toml` change. Row conversion via `table.to_pylist()` is fine at ~8,000 rows per file.
- [ ] **Step 4: Run** `uv run pytest tests/eea && uv run mypy src && uv run ruff check src tests`; expected PASS. **Step 5: Commit** (`feat(eea): models and parsers`).

### Task 4: `EEAClient`

**Files:**
- Create: `src/canairy/eea/_client.py`, `tests/eea/test_eea_client_offline.py`
- Modify: `src/canairy/eea/__init__.py` (exports: `EEAClient`, `EEACountry`, `EEAPollutant`, `EEASummary`, `EEAFileRef`, `EEAFileResult`, `EEAObservation`)

**Interfaces:**
- Consumes: everything from Task 3; `build_client`, `UBA_RETRY_STATUSES` from `canairy._http`.
- Produces: `EEAClient(*, cache: bool = True)` with `BASE_URL`; `self._api` (`build_client(API_RETRY_STATUSES, cache=cache)`, `API_RETRY_STATUSES = frozenset({429, 502, 503, 504})`) and `self._blob` (`build_client(UBA_RETRY_STATUSES, cache=False)`); `get_countries() -> list[EEACountry]` (`GET /Country`); `get_pollutants() -> list[EEAPollutant]` (`GET /Pollutant`); `get_summary(countries: Sequence[str], pollutants: Sequence[str], dataset: int, start: datetime | None = None, end: datetime | None = None) -> EEASummary` (`POST /DownloadSummary`); `get_file_urls(` same parameters `) -> list[EEAFileRef]` (`POST /ParquetFile/urls`, CSV answer); `read_file(url: str, *, etag: str | None = None, last_modified: str | None = None, start: datetime | None = None, end: datetime | None = None) -> EEAFileResult`.
- Behaviour: `read_file` sends `If-None-Match: <etag>` and `If-Modified-Since: <last_modified>` when given; 304 → `EEAFileResult(modified=False, etag=<response ETag or the passed one>, last_modified=<likewise>, observations=[])` without parsing; 200 → parse with the response's `ETag`/`Last-Modified` raw strings; other statuses `raise_for_status()`. Naive `start`/`end` are Europe/Berlin, converted to `EEA_TZ` for filtering and to UTC for API bodies; `start >= end` raises `ValueError`.

- [ ] **Step 1: Write failing tests** (clients get `build_transport(httpx2.MockTransport(handler))` assigned to `_api`/`_blob` as in `tests/hb/test_hb_client_offline.py`): `test_get_file_urls_posts_quirky_body_and_parses_csv` (path `/ParquetFile/urls`, JSON body equals the dump, result stations); `test_get_file_urls_header_only_is_empty`; `test_get_countries_and_pollutants`; `test_get_summary`; `test_read_file_sends_validators`; `test_read_file_304_returns_not_modified_without_parsing_or_pyarrow` (pyarrow import blocked; body parse never called); `test_read_file_304_without_headers_keeps_passed_validators`; `test_read_file_200_returns_new_validators_and_rows`; `test_read_file_retries_503_then_succeeds` (patch `_http.time` like `tests/test_http.py` so no real sleeping); `test_read_file_permanent_503_raises_httpstatuserror`; `test_api_500_is_not_retried` (one request seen, `HTTPStatusError`); `test_blob_client_never_writes_cache` (`cache=True` client, run in `tmp_path`, no `.cache` directory afterwards, see `tests/test_cache_switch.py`); `test_start_after_end_raises_valueerror`.
- [ ] **Step 2: Run** `uv run pytest tests/eea/test_eea_client_offline.py`; expected FAIL.
- [ ] **Step 3: Implement.** One private `_post(endpoint, params)` helper; 304 is checked before `raise_for_status`.
- [ ] **Step 4: Run** `uv run pytest tests/eea tests/test_http.py && uv run mypy src && uv run ruff check src tests`; expected PASS. **Step 5: Commit** (`feat(eea): EEAClient`).

### Task 5: Live tests, docs, CLAUDE.md

**Files:**
- Create: `tests/eea/test_eea_client.py`
- Modify: `docs/apis/eea.md` (usage, API shape, limits table with the 2026-12-14 measurements, open points), `docs/apis/index.md` (EEA entry), `zensical.toml` (nav entry under "Air quality APIs in Germany"), `README.md` (install extra, client list), `CLAUDE.md` (project list, EEA specifics paragraph, offline/integration test lists, `uv sync --extra`/dev note, ignore flags in the offline pytest command)

**Interfaces:** consumes Task 4's public API only.

- [ ] **Step 1: Write live tests** (network): `test_get_pollutants_contains_collected_ones` (the seven notations); `test_get_file_urls_de_no2_has_hundreds_of_files` (≥ 300; `EEAFileRef` stations start with `DE`); `test_read_file_twice_second_is_not_modified` (one DE NO2 file: second call with the first call's `etag`/`last_modified` → `modified is False`); `test_read_file_marks_placeholders` (at least one `is_placeholder` row or the newest `end` ≤ now). Each uses `cache=False`.
- [ ] **Step 2: Run** `uv run pytest tests/eea/test_eea_client.py`; expected PASS (network).
- [ ] **Step 3: Docs.** Write `docs/apis/eea.md` from the design's findings plus Task 2's results; link it from the survey and nav; README and CLAUDE.md as listed.
- [ ] **Step 4: Verify** `uv run pytest` (full), `uv run ruff check src tests`, `uv run mypy src`, `uv run --group docs zensical build --strict`; all pass. **Step 5: Commit** (`docs(eea): usage, findings, live tests`).
- [ ] **Step 6: Hand-off note for the probe repository** (do not edit it): list the final method names and the measured full-pass time (1,941 files; expected ~3 min at 600/min) for the update of its plan's Task 5 and P2 bullet.
