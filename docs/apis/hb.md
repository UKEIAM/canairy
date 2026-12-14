# Bremen (HB)

| | |
|---|---|
| Module | `canairy.hb` (`HBClient`) |
| Network | [Bremer Luftüberwachungssystem](https://bremen.luftmessnetz.de) (BLUES) |
| Source | CSV export of the luftmessnetz frontend, `https://bremen.luftmessnetz.de/station/<code>.csv` |
| Coverage | 9 stations; hourly and daily values |

Bremen runs the same luftmessnetz software as [Hamburg](hh.md#the-luftmessnetz-software) and
[Berlin](be.md), but `/api/*` answers 404, so the JSON API is not available. The station pages
offer a CSV export, which `HBClient` uses. Stations come from the embedded JSON of the `/lqi`
page.

## Usage

```python
from datetime import datetime

from canairy.hb import HBClient

hb = HBClient()
print([s.code for s in hb.get_stations()][:3])   # ['DEHB013', 'DEHB001', 'DEHB004']

values = hb.get_data("DEHB001", datetime(2026, 12, 8, 14), datetime(2026, 12, 9, 14))
v = values[0]
print(v.datetime, v.component, v.unit, v.value)
# 2026-12-08 14:00:00+01:00 Feinstaub (PM10) µg/m³ 4.0

# Meteorology and daily values
hb.get_data("DEHB013", datetime(2026, 12, 8), datetime(2026, 12, 9), group="meteorology")
hb.get_data("DEHB001", datetime(2026, 1, 1), datetime(2026, 12, 9), period="24h")
```

| Model | Content |
|---|---|
| `HBStation` | `code` (`DEHB001`), `name`, `lat`, `lng` |
| `HBValue` | `datetime`, `station`, `component`, `unit`, `period` (`1h`/`24h`), `value` (`None` if missing) |

`get_data` returns one `HBValue` per row and component, **oldest first**. Naive datetimes are
Berlin local time, aware ones are converted. The API works on whole hours: minutes are
dropped and the hour of `end` is included. For `period="24h"` both ends are truncated to the
date: daily rows are labelled with the date, and the server silently drops the first day if
`start[hour]` is not 0.

## Findings and limitations

- **Components have only German names**, no codes (`Feinstaub (PM10)`, `Stickstoffdioxid`,
  `Stickoxide`, `Stickstoffmonoxid`, `Ozon`, `Schwefeldioxid`, `Kohlenstoffmonoxid`; meteorology
  at DEHB013: `Windrichtung`, `Windgeschwindigkeit`, `Temperatur`, `rel. Luftfeuchte`). The set
  differs per station and per `group` (`pollution`, `meteorology`). Stations without
  meteorology answer `group=meteorology` with only the header: `get_data` returns `[]`.
- **CSV layout:** four header lines (station, component, unit, "Messzeit … MESZ bzw. MEZ" with
  `Stundenwerte`/`Tageswerte`), a blank line, then `08.12.2026 14:00;4;20;…` with `;` as
  separator, a decimal point and empty cells for missing values. UTF-8. Daily rows carry only
  the date.
- **Time stamps of hourly rows mark the end of the hour** and are Berlin wall-clock time
  (CET/CEST). Daily rows carry the date, returned as 00:00 Berlin (the start of that day). Checked
  against [UBA](uba.md) for DEHB001 (NO₂ and O₃, December 2026): 159 of 160 values are equal when
  an HB label `t` is compared with the UBA hour starting at `t − 1 h`. UBA counts in fixed CET,
  HB in local time: in summer the two differ by one hour (154 of 159 equal in July once both are
  converted to UTC).
- **DST:** on the spring day the label 02:00 does not exist (`01:00` is followed by `03:00`). On
  the autumn day the repeated hour is collapsed: the labels run `01:00` (CEST), `02:00`,
  `03:00` (CET). The `02:00` row is **empty** in every column and one further hour is absent
  entirely: the two intervals 23:00–00:00 and 00:00–01:00 UTC have no data, two hours in total. `canairy` attaches Europe/Berlin to every label and returns `None` for the
  empty cells. With UBA mapped to UTC all other hours match (67 of 67 values on each of the
  transition weekends).
- **Silent range truncation** (measured 2026-12-10, HTTP 200, no hint): the API moves a custom
  `start` forward to `end − 365 days` for `1h` and to `end − 10 calendar years` for `24h`
  (end `2024-12-31 23:00` gives a first row `2024-01-01 23:00`, so the hourly limit is a day
  count, not a calendar year). `RANGE_LIMITS` and `split_range` in `canairy/hb/_client.py` encode
  this; `get_data` requests longer ranges window by window (365 and 3650 days). Both ends of a
  request are inclusive, so the windows are one row (one hour or one day) apart and need no
  de-duplication. The
  `8hg`, `24hg`, `1m` and `1y` periods and the non-custom timespans (`lastday`, `all`, …)
  exist on the website but are not exposed or probed.
- **Errors:** an unknown period answers HTTP 400 (HTML), an unknown station 404; both raise
  `httpx2.HTTPStatusError`.
- **Caching:** `Cache-Control: max-age=300`, so responses are cached for 5 minutes. Pass `cache=False` to the client to always fetch fresh data (see [Disabling the cache](../http.md#disabling-the-cache)).
- **Missing values:** a 1-year query of DEHB001 NO₂ had 120 of 8761 hours empty.
