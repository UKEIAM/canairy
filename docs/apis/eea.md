# European Environment Agency (EEA)

| | |
|---|---|
| Module | `canairy.eea` (`EEAClient`) |
| Network | European Environment Agency, air quality downloads service |
| Source | Downloads API `https://eeadmz1-downloads-api-appservice.azurewebsites.net` (Swagger at `/swagger/index.html`) plus Parquet files on Azure blob hosts |
| Coverage | all reporting countries; dataset 1 (E2a, up-to-date data) is the one used here |

This page holds the findings. Everything below was measured on 2026-12-14.

## Usage

```python
from datetime import datetime

from canairy.eea import EEAClient

eea = EEAClient(cache=False)

# One request per pollutant; the date range hardly filters the listing.
files = eea.get_file_urls(["DE"], ["NO2"], dataset=1)
ref = next(f for f in files if f.station == "DEBB021")

first = eea.read_file(ref.url, start=datetime(2026, 12, 13), end=datetime(2026, 12, 14))
for obs in first.observations[:2]:
    print(obs.end, obs.value, obs.validity, obs.is_placeholder)

# Next time, ask only for changes: a 304 returns no rows and parses nothing.
again = eea.read_file(ref.url, etag=first.etag, last_modified=first.last_modified)
print(again.modified)  # False while the file is unchanged
```

| Method | Endpoint | Returns |
|---|---|---|
| `get_countries()` | `GET /Country` | `list[EEACountry]` |
| `get_pollutants()` | `GET /Pollutant` | `list[EEAPollutant]` |
| `get_summary(countries, pollutants, dataset, start, end)` | `POST /DownloadSummary` | `EEASummary` (files, MB) |
| `get_file_urls(countries, pollutants, dataset, start, end)` | `POST /ParquetFile/urls` | `list[EEAFileRef]` |
| `read_file(url, etag=, last_modified=, start=, end=)` | `GET` on the blob host | `EEAFileResult` |

Reading files needs `pyarrow`: `pip install 'canairy[eea]'`; the other methods work without it.
`read_file` never uses the cache (`cache` only applies to the API host) and returns
`EEAObservation`s with aware CET datetimes, `value` as `float` (`None` for placeholders),
`validity`, `verification` and `is_placeholder`. A range keeps only intervals completely inside
it; naive datetimes are Europe/Berlin. Rows come oldest first.

## Findings

### API

- `POST /ParquetFile/urls` takes a JSON body (`ParquetDownloadDataDTO`) but answers with **CSV**
  (`Content-Type: text/csv`, a BOM, the header `ParquetFileUrl`, one blob URL per line).
  The body needs `"cities": []`, `"source": "API"` and `"aggregationType": "hour"`, otherwise the
  API answers HTTP 500 "Processing error". `pollutants` are notations (`NO2`, `PM2.5`),
  `countries` are codes (`DE`), `dataset` is an integer (1 = Up To Date E2a, 2 = E1a,
  3 = historical AirBase, 5 = gap-filled E2a; 4 is inferred, not confirmed).
- `POST /DownloadSummary` takes the same body and returns `{"numberFiles": 402, "size": 86}`;
  `size` is in **MB** (86 MB for 402 files, about 0.2 MB per file).
- `GET /Pollutant` lists 648 pollutants (`notation`, `id`, `pk`, `code`); the seven collected ones:
  SO2 1, CO 10, NO 38, PM10 5, PM2.5 6001, O3 7, NO2 8. `GET /Country` lists `countryCode`,
  `countryName`. `GET /Version` returns a bare string.
- **The date range hardly filters the listing.** NO2 in DE, dataset 1: a one-day window 402 files,
  a one-year window 396, a window in 2020 402, no dates at all 402. Treat the listing as "all
  files of the country and pollutant"; filter by file content.
- Files for DE, dataset 1: NO 389, NO2 402, PM10 360, PM2.5 349, O3 283, SO2 85, CO 73 (1,941).

### Files

- URL: `https://eeadmz1batchservice02.blob.core.windows.net/airquality-p/DE/SPO.DE_<station>_<token>_dataGroup1.parquet`.
  The blob host is a different host from the API host and its number may change.
- **The pollutant token in the file name is not the notation**: PM10 files carry `PM1`, PM2.5
  files `PM2` (all other collected pollutants carry their notation). The `Pollutant` column
  inside the file (5, 6001, …) is the authoritative pollutant. All 1,941 file names of the seven
  pollutants match `^SPO\.(?P<country>[A-Z]{2})_(?P<station>.+)_(?P<token>.+)_dataGroup(?P<group>\d+)\.parquet$`;
  all are data group 1.
- A file is about 244 KB and holds the history of the current year so far (8,328 hourly rows for
  `DEBB021` NO2), not only the listed range. Columns: `Samplingpoint`, `Pollutant` (int32),
  `Start`, `End` (naive timestamps), `Value` (decimal128), `Unit`, `AggType`, `Validity`,
  `Verification`, `ResultTime`, `DataCapture`, `FkObservationLog`. Rows to the end of the current
  day are placeholders: `Value = -999`, `Validity = -1`, `Verification = 3`.
- Blob responses carry `ETag` and `Last-Modified` but no `Cache-Control`. `If-None-Match` with
  the real ETag answers **304**; `If-None-Match: *` does not (full 200).

### Time labels

- `Start` and `End` are **fixed CET (UTC+1) all year** and `End` marks the end of the hour, like
  UBA. Hourly NO2 and O3 at `DEBB021`, `DEBY004`, `DENW008` (plus `DEHH070`, `DEBE056`,
  `DEHE042` in December) against UBA (`date_end`): in a December week and a July week the
  correlation is 0.991–1.0 at shift 0 and clearly lower at ±1 h and ±2 h (0.37–0.96); the mean
  absolute error at shift 0 is 0.24–0.29, the rounding of UBA's integers.
- `ResultTime` is CET as well: its newest value (12:47) lies after the file's `Last-Modified`
  (12:01 GMT), which cannot be true in UTC.
- EEA station codes are UBA's station codes (`DEBB021`, `DEHH070`, … are accepted by
  `UBAClient.get_measures` and return the same values).

### Validity and verification codes

Observed over 20 files per pollutant (`Validity` / `Verification`): `Validity` takes the values
-99, -1, 1, 2, 3 and 4, `Verification` 2 and 3. Rows with `Validity -1` and `Value -999` are
placeholders. The codes are used unevenly: ozone files carry 4 almost throughout, NO2, NO and PM
mostly 1, SO2 and CO also 2 and 3. The meanings are **unverified**: the EEA vocabularies
(`dd.eionet.europa.eu/vocabulary/aq/observationvalidity` and `…/observationverification`)
answered HTTP 503 on 2026-12-14, and a web search only suggested that 3 is "valid but below the
detection limit" and 4 "valid for ozone (CCQM.O3.2019)". Do not rely on them. `Value` is never NULL in the sampled
files.

## Rate limits

Ramped on 2026-12-14, stopping at the first refusal: the blob host answered 660 conditional
GETs, up to 80 requests/s, all with 304 (median 33–38 ms). `canairy` allows 600 requests per
minute for the blob hosts (one shared budget); see [HTTP behaviour](../http.md#rate-limiting).
The API host was not ramped (one request per listing is enough) and keeps the default of 120.
