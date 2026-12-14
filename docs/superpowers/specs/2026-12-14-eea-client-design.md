# EEA client and per-host rate budgets: design

Prerequisite P2 of the API probe (`/projects/canairy-api-probe`, plan `docs/superpowers/plans/2026-12-14-collector.md`).
Approach, optional dependency and the limit measurements were decided by the user in conversation on 2026-12-14;
this document writes them down. Pending the user's approval.

## Intent

The probe polls EEA dataset 1 (E2a, up-to-date data) every 15 minutes to measure the delay of the chain
state network → UBA → EEA and to archive provisional values. It must detect cheaply which files changed and read only
those. canairy needs an EEA client for that; the probe also needs the rate limit not to be the bottleneck.

## Goals

- `canairy.eea.EEAClient` over the downloads API `https://eeadmz1-downloads-api-appservice.azurewebsites.net`:
  list files per country/pollutant/dataset/time range, read one Parquet file, with **conditional requests**.
- Per-host rate budgets in `canairy._http` (a table, default unchanged at 120 calls / 60 s), with raised values only
  where measured (below).
- `cache: bool = True` keyword like every other client; must work with `cache=False`.
- Docs (`docs/apis/eea.md`, survey, `docs/http.md`) and CLAUDE.md updated together with the code.

## Non-goals

- Datasets other than the ones passed by the caller are not special-cased: `dataset` is a parameter, the probe uses 1.
- No raster endpoints (`/Raster*`), no city endpoints, no async/e-mail download endpoints (`/ParquetFile/async*`,
  `email`), no `/List`. Not needed, nothing to test them against.
- No analysis, no data frames: rows are pydantic models.

## Anti-goals

- Making canairy heavier for users of the other seven clients (hence the optional extra).
- Raising a limit without a measurement; getting an IP blocked (MV did refuse connections on 2026-12-10, cause unknown).
- Putting any personal data (e-mail, name) in a request: the `email` field of the API is never set.

## Constraints

- Python 3.12-3.15 (mypy checks 3.12); `pyarrow` has a cp315 wheel (checked 2026-12-14, 26.0.1).
- Offline tests use `httpx2.MockTransport` through `build_transport`; live tests go in `tests/eea/test_eea_client.py` and are
  listed with the other integration tests in CLAUDE.md.
- Rate limiter sits below the cache and below the retry layer (unchanged); limits stay per host, process-wide.
- Parquet is read from bytes (`io.BytesIO(response.content)`): files are ~250 KB, no streaming needed.

## Approaches considered

1. **Minimal client + higher limit for the blob host** (chosen). Four things: countries, pollutants, file listing,
   file reading with validators. Per-host budget table in `_http`.
2. Same client, limit left at 120/min: one conditional pass over the 1,941 DE files of the seven collected pollutants takes
   ~16 min, longer than the 15-minute cycle; the probe would have to read pollutants every 2-3 cycles and EEA first-seen
   times would be 30-45 min coarse. Rejected for that reason.
3. Full API surface (cities, rasters, async downloads, all datasets): no use, no test target. Rejected.

## Decisions

### Optional dependency

`pyarrow` is an optional extra: `pip install canairy[eea]` (`[project.optional-dependencies] eea = ["pyarrow>=…"]`; also
in the `dev` group so tests run). `canairy.eea` imports it lazily where files are read and raises an `ImportError` that names
the extra. Listing files (`get_*` metadata methods) works without it.

### Findings from probing (2026-12-14, to go into `docs/apis/eea.md`)

- `POST /ParquetFile/urls` returns **CSV** (`Content-Type: text/csv`, BOM, header `ParquetFileUrl`, one blob URL per line)
  although the request is JSON. Request body (`ParquetDownloadDataDTO`) needs `"cities": []`, `"source": "API"`,
  `"aggregationType": "hour"` (otherwise 500 "Processing error", as found earlier); `dateTimeStart`/`dateTimeEnd` ISO,
  `dataset` int, `pollutants` notations (`NO2`, `PM2.5`, …), `countries` codes (`DE`).
- `POST /DownloadSummary` returns `{"numberFiles", "size"}` (size in MB, apparently). `GET /Pollutant` gives `notation`, `id`,
  `pk`, `code` (648 entries; the seven collected ones: SO2 1, CO 10, NO 38, PM10 5, PM2.5 6001, O3 7, NO2 8). `GET /Country`
  gives `countryCode`, `countryName`. `GET /Version` returns a bare string (`Raster1`).
- File counts for DE, dataset 1: NO 389, NO2 402, PM10 360, PM2.5 349, O3 283, SO2 85, CO 73 = 1,941.
- File URL: `https://eeadmz1batchservice02.blob.core.windows.net/airquality-p/DE/SPO.DE_<station>_<pollutant>_dataGroup1.parquet`
  (e.g. `SPO.DE_DEBB021_NO2_dataGroup1`). The blob host is a **different host** from the API host.
- A file is ~244 KB and holds the whole history (8,328 hourly rows ≈ 11 months for `DEBB021` NO2), not only the requested
  range; so reading should be able to filter by time. Columns: `Samplingpoint`, `Pollutant` (int), `Start`, `End`
  (naive timestamps), `Value` (decimal128), `Unit`, `AggType`, `Validity`, `Verification`, `ResultTime`, `DataCapture`,
  `FkObservationLog`. Rows to the end of the current day are placeholders (`Value=-999`, `Validity=-1`, `Verification=3`).
- Blob responses carry `ETag` (e.g. `0x8DF59D262253998`) and `Last-Modified`, no `Cache-Control`. `If-None-Match: <etag>`
  answers **304**; `If-None-Match: *` does **not** (full 200), so a real ETag is needed.
- Time zone is unverified: `Last-Modified` 11:07 GMT while the newest `ResultTime` is 11:47, so `ResultTime` is probably CET
  (UTC+1), like UBA. See "Left to the builder".

### Rate measurements (2026-12-14, ramped, stopping at the first non-success)

| Host | Request | Reached | Result |
|---|---|---|---|
| EEA blob (`eeadmz1batchservice02.blob.core.windows.net`) | conditional GET with real ETag | 80/s (4,800/min), 660 requests | all 304, median 33-38 ms |
| `hamburg.luftmessnetz.de`, `luftdaten.berlin.de` | `GET /api/cores` | 10/s (600/min), 180 requests each | all 200, median 14-19 ms |
| `luftqualitaet.nrw.de` | `basis.php?tabelle=komponente` | 10/s, 180 requests | all 200, median 26-34 ms |
| `luftdaten.umweltbundesamt.de` | `scopes/json` | 10/s | **429 on 20 of 100**, after ~160 requests in one minute |

Not probed: the EEA API host (one request per cycle is enough), MV, BY, HB, NI (kept at the default on purpose until the
collector has shown them stable). UBA's limit therefore appears to lie near 160/min: **UBA stays at 120**.

### Per-host budgets

`canairy._http` gets a table host → `(calls, period)`; `limiter_for(host)` uses it, the default stays `CALLS = 120` / `PERIOD = 60`.
Values (the user asked to go "gently", i.e. well below what was measured):

- EEA blob host: **600 / 60 s**. A full pass over 1,941 files takes about 3 minutes.
- HH, BE, NRW hosts: **300 / 60 s**.
- Everything else, including UBA and the EEA API host: unchanged 120 / 60 s.

Blob hosts of the form `eeadmz1batchservice<NN>.blob.core.windows.net` may change over time; the table key should
match that pattern rather than one exact host name (builder's call how, e.g. a suffix/prefix rule).

### Client surface (provisional names; the builder fixes the final ones)

- `EEAClient(*, cache: bool = True)`; `BASE_URL` for the API host.
- `get_countries() -> list[EEACountry]`, `get_pollutants() -> list[EEAPollutant]`.
- `get_file_urls(countries, pollutants, dataset, start, end) -> list[EEAFileRef]` (URL, station code, pollutant notation,
  parsed from `SPO.DE_DEBB021_NO2_dataGroup1`); builds a params model with the quirks (`cities=[]`, `source="API"`,
  `aggregationType="hour"`) as fixed defaults; `get_summary(...)` for the cheap count.
- `read_file(url, *, etag=None, last_modified=None, start=None, end=None) -> EEAFileResult`: sends `If-None-Match` /
  `If-Modified-Since` when given; the result says `modified: bool`, carries the **new** `etag`/`last_modified` (also on 304 when
  the server sends them) and the rows (`EEAObservation` with `start`, `end`, `value: float | None`, `validity`,
  `verification`, `result_time`, `is_placeholder`) restricted to `[start, end]` if given. On 304 no body is parsed. 304 must not
  go through `raise_for_status` (httpx treats it as an error).
- Placeholder rows are returned but marked (`is_placeholder` ⇔ `Value == -999` and `Validity == -1`); `value` is `None` for them.
- `read_file` always revalidates against the server (no heuristic cache hit, even with `cache=True`), because stale answers
  are exactly what the caller is trying to avoid.

### Docs and tests

- New `docs/apis/eea.md` (usage, findings above, limits, open points), entry in `zensical.toml` nav and the survey
  `docs/apis/index.md`; `docs/http.md` gets the per-host budget table; CLAUDE.md gets the `canairy.eea` paragraph, the
  changed `RateLimitTransport` paragraph and the new test files in the offline/integration lists.
- Offline tests: params quirks, CSV URL parsing (BOM), station/pollutant extraction, 304 path (mock), 200 path with a small
  Parquet fixture built in the test with `pyarrow`, placeholder marking, time-range filter, missing-pyarrow error (monkeypatched
  import), per-host limiter table. Live tests: `get_file_urls` DE/NO2, `read_file` twice with the validators from the first call
  (second is not modified).
- `uv.lock` updated; CI offline and live jobs unchanged apart from the new files (the dev group provides `pyarrow`).

### Calls made after the builder check (my calls, marked for review)

- **Caching of file reads:** `read_file` never caches. `EEAClient` keeps two internal HTTP clients: one for the API host
  (honours `cache`) and one for the blob host, always built with `cache=False`. Nothing is written to `.cache/` for Parquet
  files (1,941 files × ~250 KB would be ~470 MB), and no change to `_http.build_client` is needed for this.
- **Retries:** the blob client retries 429 and 5xx (`UBA_RETRY_STATUSES`; Azure answers 503 "ServerBusy" under load). The API
  client retries only 429, 502, 503, 504, not 500, because the API answers a malformed body with 500 "Processing error" and
  retrying that is wasted budget. Other 4xx raise `httpx2.HTTPStatusError`; 304 is returned as "not modified".
- **Budget buckets:** all blob hosts matching `eeadmz1batchservice*.blob.core.windows.net` share **one** limiter, resolved at
  lookup time in `limiter_for`.
- **Time zone:** verifying `Start`/`End`/`ResultTime` against UBA is a step of the build (live calls, stations present in both
  networks). The client returns aware datetimes with fixed offsets in the verified zone. If the check is inconclusive, the
  builder stops and asks instead of guessing. Datetime arguments (`start`, `end`) follow the other clients: aware values are
  honoured, naive ones are Europe/Berlin; they are converted to the file's zone for filtering and to UTC for the API request.
- **`get_file_urls` ranges:** the client passes the range through and does not filter locally. If the endpoint turns out to
  ignore the range, `docs/apis/eea.md` says so and the probe handles it. Whether the range filters files is probed during the
  build, as are the effects of omitting it.
- **pyarrow errors:** the `ImportError` is raised only when a response body has to be parsed, so a 304 and all listing methods
  work without `pyarrow`.
- **Placeholders and values:** `is_placeholder` ⇔ `Value == -999` and `Validity == -1`, as above; any other row keeps its value.
  `Decimal` values are converted to `float` (the data has few digits; precision is not an issue).
- **Public names:** result models carry the `EEA` prefix and are exported; the request params model stays internal.

## Left to the builder

- Final class/method names, result type shape, and how the host table matches the blob host pattern.
- The time zone of `Start`/`End`/`ResultTime`: verify against UBA for stations present in both (is `DEBB032` the same code?);
  return aware datetimes with fixed offsets (not `ZoneInfo`) once verified, and document it. Until verified, say so in the docs.
- Meaning of `Validity` and `Verification` values (EEA vocabularies); document the ones observed.
- Whether `/ParquetFile/urls` can list only files that have data in a given window (the probe needs it to avoid stale
  stations), and what happens when `dateTimeStart`/`dateTimeEnd` are omitted.
- Whether `get_file_urls` should chunk by pollutant (one request per pollutant is fine at one request per cycle).
- `DownloadSummary.size` unit (looks like MB).

## After this lands

The probe plan's Task 5 and the P2 bullet get the real interface and the measured numbers (full conditional pass ≈ 3 min, so
EEA can be polled every cycle for all seven pollutants). That edit belongs to the probe repository and is not part of this change.
