# Umweltbundesamt (UBA)

| | |
|---|---|
| Module | `canairy.uba` (`UBAClient`) |
| Network | [Umweltbundesamt](https://luftdaten.umweltbundesamt.de), federal collection of all state networks |
| API | `https://luftdaten.umweltbundesamt.de/api/air-data/v4`, URLs are `{BASE_URL}/{endpoint}/json` |
| Coverage | all of Germany (~2,400 stations, incl. closed ones), measurements from 2016-01-01 |

## Usage

```python
from datetime import datetime

from canairy.uba import UBAClient

uba = UBAClient()

# Hourly NO₂ at Hamburg-Sternschanze (DEHH008), 1 January 2024, 00:00–05:00
res = uba.get_measures(
    datetime(2024, 1, 1, 0),
    datetime(2024, 1, 1, 5),  # inclusive
    station="DEHH008",        # station code or numeric id
    component=5,              # NO2
    scope=2,                  # one-hour average
)

for m in res.data:
    print(m.date_start, m.value, m.index)
# 2024-01-01 00:00:00 45.0 2
# 2024-01-01 01:00:00 33.0 1
# ...
```

| Method | Endpoint | Returns |
|---|---|---|
| `get_stations(usage=, dt_start=, dt_stop=, lang=)` | `stations` | `UBAStationGetResponse` |
| `get_networks(lang=)` | `networks` | `UBANetworksGetResponse` |
| `get_components(lang=)` | `components` | `UBAComponentsGetResponse` |
| `get_scopes(lang=)` | `scopes` | `UBAScopesGetResponse` |
| `get_measures(dt_start, dt_stop, station, component, scope)` | `measures` | `UBAMeasuresGetResponse` |
| `get_measures_limits()` | `measureslimits` | `UBAMeasuresLimitsGetResponse` |
| `get_thresholds(use, component_id, scope_id)` | `thresholds` | `UBAThresholdsGetResponse` |

Each response model has a `data` list. Pass `lang="en"` for English names; the default is
German.

### Components and scopes

Components (pollutants) and scopes (averaging types) are numeric ids. Look them up with the
metadata endpoints:

```python
for c in uba.get_components(lang="en").data:
    print(c.id, c.code, c.unit, c.name)
# 1 PM10 µg/m³ Particulate matter
# 3 O3 µg/m³ Ozone
# 5 NO2 µg/m³ Nitrogen dioxide
# 9 PM2 µg/m³ Particulate matter  ← PM2.5
# ...

for s in uba.get_scopes(lang="en").data:
    print(s.id, s.code, s.name)
# 1 1TMW Daily average
# 2 1SMW One hour average
# ...
```

**Pollutants only, and only six with data.** The API has no meteorological data (temperature,
wind, humidity, …). `get_components()` lists 12 pollutants, but `get_measures_limits()` had
series for only six of them on 2026-12-09:

| Component | Scopes | Stations |
|---|---|---|
| NO2 | `1SMW`, `1SMW_MAX` | 469 |
| PM10 | `1SMW`, `1SMW_MAX`, `1TMW`, `1TMWGL` | 409–458 |
| PM2 (PM2.5) | `1SMW`, `1SMW_MAX`, `1TMW`, `1TMWGL` | 385 |
| O3 | `1SMW`, `1SMW_MAX`, `8SMW`, `8SMW_MAX` | 313 |
| SO2 | `1SMW`, `1SMW_MAX`, `1TMW` | 151 |
| CO | `1SMW`, `1SMW_MAX`, `8SMW`, `8SMW_MAX` | 88–116 |

Benzene (`CHB`) and the particulate-matter constituents lead, arsenic, cadmium, nickel and
benzo(a)pyrene (`PM10PB`, `PM10AS`, `PM10CD`, `PM10NI`, `PM10BAP`) are listed without any data.
For meteorology, use the state clients: [NRW](nrw.md) (e.g. wind speed and direction),
[NI](ni.md) (temperature, pressure, wind, humidity, radiation, UV, CO2), and the
`meteorology` components of [HH](hh.md) and [BE](be.md).

### Stations

```python
from canairy.uba.utils import filter_stations_active, filter_stations_by_network

stations = uba.get_stations(lang="en").data        # ~2,400 stations, incl. closed ones
networks = uba.get_networks(lang="en").data

hamburg = filter_stations_by_network(stations, networks, "HH")
running = filter_stations_active(hamburg, "2020-01-01", "2024-12-31")
```

- `filter_stations_by_network` matches the network by any of its fields, e.g. the state code
  (`"HH"`, case insensitive) or its id.
- `filter_stations_active` keeps stations active during the whole period, judged by
  `active_from`/`active_to` only; see [active stations without current data](#timeliness).

### Data availability

`get_measures_limits()` returns the first and last measurement start for every
scope × component × station combination in one fast call, which is much cheaper than probing
`get_measures` per station. Combinations without data are absent (spot-checked against
`measures`). The [bulk downloader](../downloader.md) uses it to skip empty combinations.

### Timeliness

Hourly values are provisional near-real-time data, delayed by about 1.5 hours. Measured on
2026-12-09 at 10:33 CET for Hamburg-Sternschanze (`DEHH008`): the newest `1SMW` interval was
08:00–09:00 for all components, in both `measures` and `measureslimits`. At 10:38 every
reporting Hamburg station had the same newest interval in `measureslimits`, and Habichtstraße
(`DEHH068`) confirmed it in `measures` (NO2, PM10, PM2.5). Berlin showed the same at 10:42:
all 15 stations with current data ended at 09:00, confirmed in `measures` for five of them.
NRW at 10:48 and Niedersachsen at 10:50 likewise: all 61 and 28 stations with current data
ended at 09:00. Rolling scopes
(`8SMW`, `1TMWGL`) end at the same hour; daily scopes (`1TMW`, `*_MAX`) lagged a day further
(`measureslimits` reported their last start as the previous day 11:00).

The Hamburg, Berlin, [NRW](nrw.md) and [Niedersachsen](ni.md) networks' own APIs had the next hour (09:00–10:00) at the
same moment, with identical values for the overlapping hours (NRW's rounded to integers), so UBA republishes the state data about an hour
later. One exception: at Berlin `mc042` the newest UBA hour differed from BLUME's (NO2 32 vs
35 µg/m³), so provisional values can still change. NRW values below the detection limit (`<10`
µg/m³ PM10) appear in UBA as the rounded raw value. When
comparing, match UBA's `date_end` to the [luftmessnetz](hh.md#responses) timestamps, which mark
the end of the interval. For the latest values of a state, prefer its own client.

!!! warning "Active stations without current data"

    A station listed as active (`active_to` empty) may have no current data. Checked on
    2026-12-09 (stations with current hourly data / stations UBA lists as active):

    | Network | Current / active | Without current data |
    |---|---|---|
    | Hamburg | 11 / 15 | hourly data ended in 2020 (`DEHH033`, `DEHH072`, `DEHH073`), no data (`DEHH057`); some components of `DEHH068` and `DEHH070` ended in 2022 |
    | Berlin | 15 / 59 | passive-sampler sites and former East Berlin stations ([details](be.md#active-stations-compared-with-uba)) |
    | NRW | 61 / 193 | mostly passive-sampler sites, whose data UBA does not publish ([details](nrw.md#stations-compared-with-uba)) |
    | Niedersachsen | 28 / 117 | 88 without any data, 1 ended in 2019; the 28 are exactly the stations in the [LÜN file](ni.md) |

    `filter_stations_active` relies on `active_to` and keeps these stations. To find stations
    with current values, check `get_measures_limits()` instead.

    `measureslimits` counts rows without a value, too: UBA serves hourly rows for the closed
    station `DENW259` (`active_to` 2025-12-31) up to the current hour, all `null`, so it looks
    current. Check for non-null values with `get_measures` when it matters.

## Findings and limitations

- **Station is optional in the API, required in `canairy`**: `measures` without a `station`
  parameter used to fail with HTTP 500, but on 2026-12-14 it returned all 408 stations with data
  for NO₂ `1SMW`: one day 0.2 s / 0.5 MB, one week 3 s / 3.9 MB, one month 14 s / 17 MB. This is
  not in UBA's interface description, so it may change. `get_measures` still takes exactly one
  `station` and the [bulk downloader](../downloader.md) queries per station. Probed on
  2026-12-14 (about 40 requests, `Cache-Control: no-cache`):
    - Results matched per-station queries exactly (7 component/scope pairs, 4 random stations
      each), and repeated calls were byte-identical.
    - Every station that `measureslimits` lists for the range was returned, except a few the
      per-station query also answered with nothing (`measureslimits` gives only first/last
      start, so gaps in between are not visible there). Ranges from one day (2016-01-05) to a
      year (daily NO₂, 388 stations, 8 MB, 7 s) worked; no 5xx or timeouts.
    - A few stations come back with only `null` values (0–6 per query), as in per-station calls.
    - Without data (future date, component/scope pair that nobody measures) the answer is
      HTTP 200 with an empty `data`; an unknown station id gives HTTP 409 with an HTML page;
      `station=` (empty) behaves like no station.
    - **`component` and `scope` are optional too and silently default** (HTTP 200, same shape),
      and the `request` echo does not say which were used. `canairy` keeps both required so a
      forgotten argument cannot return data for the wrong pollutant.
- **Hours 1–24**: the API counts hours 1–24. `canairy` converts `datetime`s to `(date, hour+1)`
  for requests and back (`time - 1h`, `24:00` → next day `00:00`) for responses, so you work with
  regular 0–23 hours. Results are naive datetimes.
- **Data start**: measurements start on 2016-01-01.
- **`meta` endpoint**: not wrapped. It answers (HTTP 200, ~130 KB on 2026-12-14) when given the
  parameters from UBA's interface description, e.g.
  `meta/json?use=airquality&date_from=2025-06-01&date_to=2025-06-30&time_from=1&time_to=24&lang=de`.
  The response bundles `components`, `scopes`, `limits`, `stations`, `networks` and `request`.
  Without parameters it returns only a 29-byte stub. The earlier 504 timeouts were not
  reproduced.

### Time stamps and time zone

UBA's interface description (*Schnittstellenbeschreibung Luftdaten-API*, v4, 17 December 2025)
states that **JSON data is in MEZ**, i.e. fixed CET (UTC+1) all year with no daylight saving; only
the CSV export uses MEZ/MESZ, and `canairy` does not use it. The returned naive datetimes are
therefore CET, not Berlin local time. This agrees with the comparisons against
[HB](hb.md), [MV](mv.md) and [EEA](eea.md). From the last Sunday of March to the last
Sunday of October, local time is one hour ahead of them.

UBA always gives the **end** of a measurement as `date end`; the measurement covers `date start`
to `date end`. `date_start` and `date_end` of hourly scopes are therefore one hour apart.

**Daily scopes are stamped at noon.** For scopes that refer to a whole day (`1TMW`, `1SMW_MAX`,
`8SMW_MAX`), UBA stamps the day with 12:00 as `date end`; this is only needed for its portal charts. The value
covers the full day, 00:00–24:00. `canairy` passes the stamp through, so a daily value for
2025-07-01 has `date_start=2025-07-01 11:00` and `date_end=2025-07-01 12:00` (confirmed live for
`1TMW` PM10 and `1SMW_MAX` O₃ at `DEHH008`). Use the date part only, and do not read these as
one-hour intervals. This is also why `measureslimits` reports the last start of daily
scopes as 11:00 of the previous day (see [Timeliness](#timeliness)).
- **`measureslimits`**: `measures/limits` also works, but not with the `/json` suffix.
- **Column-oriented responses**: the API returns an `indices` list naming the columns, and rows
  as positional lists keyed by numeric strings or nested station → start date dicts.
  Components and scopes are zipped against the model field order, so the field order must match
  the API's; `EXPECTED_*_INDICES` constants guard this and raise `ValueError` on drift.
  Measures are zipped against the response indices, normalized to field names.
- **Station rows** arrive as flat dicts with prefixed keys (`"type …"`, `"network …"`,
  `"setting …"`) and are regrouped into nested models.
- **Retries**: besides dropped connections, HTTP 429 and 5xx are retried with backoff; other
  4xx raise `HTTPStatusError` immediately. Responses are cached for 3 hours (see
  [HTTP behaviour](../http.md)). Pass `cache=False` to the client to always fetch fresh data
  (see [Disabling the cache](../http.md#disabling-the-cache)).
- **Schleswig-Holstein** has no API of its own; its open-data portal links to old UBA URLs.
  Use this client for SH.
