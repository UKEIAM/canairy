# Mecklenburg-Vorpommern (MV)

| | |
|---|---|
| Module | `canairy.mv` (`MVClient`) |
| Network | Landesamt für Umwelt, Naturschutz und Geologie (LUNG), portal [LUME](https://umweltportal.mv-regierung.de/lung/lume/stationswerte) |
| Source | CSV download endpoint `…/lung/lume/api/download-stationsdaten`, plus scraped HTML for stations and components |
| Coverage | 16 selectable stations, hourly values |

!!! warning "The host may block fast clients"
    `umweltportal.mv-regierung.de` refused all connections from the development machine from
    about 09:10 UTC on 2026-12-10, after a burst of roughly 25 probing requests (the LUNG's
    main site stayed reachable). It answered again on 2026-12-14, when the requests were sent
    one at a time, 10 s apart. The cause of the block is still unknown, so pace your requests.

!!! note "Time zone and label semantics verified"
    The labels are **fixed CET (+01:00) all year** and mark the **end** of the hour: a week of
    Güstrow PM2.5 in July 2026 matches UBA (`DEMV019`) with correlation 0.991 and a mean
    absolute error of 0.26 (UBA rounds to integers) at shift 0, and clearly worse at ±1 h
    (0.80, 0.94–0.97). Only one station, component and week were compared. See also
    [Time stamps across the clients](index.md#time-stamps-across-the-clients).

LUME has no documented API. The portal page offers a CSV download for one station and
component and a JSON endpoint that wraps HTML charts; `MVClient` uses the CSV endpoint for
values and scrapes the station and component menus.

## Usage

```python
from datetime import date

from canairy.mv import MVClient

mv = MVClient()
print([s.name for s in mv.get_stations()][:3])    # ['Garz', 'Göhlen', 'Gülzow']
print([c.code for c in mv.get_components(32)])    # PM10, PM2_5, NO2, O3, NO, NOx, WIG, TMP

values = mv.get_hourly(32, "PM2_5", date(2026, 12, 8), date(2026, 12, 10))
print(values[0].datetime, values[0].value)        # 2026-12-08 01:00:00+01:00 7.318
```

| Model | Content |
|---|---|
| `MVStation` | `id` (32), `name` (`Güstrow`) |
| `MVComponent` | `code` (`PM2_5`), `name` (`PM2.5`) |
| `MVValue` | `station`, `component`, `datetime`, `value` (`None` if missing) |

`get_hourly` takes whole days, both ends inclusive, and returns rows **oldest first**.
Aware datetimes are reduced to their Berlin calendar day. Ranges longer than `MAX_DAYS` (400)
are requested window by window. `MVValue.datetime` is the CSV label as an aware datetime and
marks **the end of the hour** (`ZEIT0100` = 01:00 = the hour 00:00–01:00) in fixed CET,
checked against UBA in July 2026.

!!! warning "Go easy on the server"
    The host stopped answering the development machine after about 25 requests in two
    minutes (cause unknown). `canairy`'s default budget is 120 requests per minute per host, so a
    loop over all 16 stations × 8 components can exceed what MV tolerates. Pace bulk downloads
    yourself and prefer long ranges (up to 400 days per request) to many short ones.

## Findings

- **CSV:** `Stationsname,StationsID,Komponente,Datum,Zeit,Wert`, rows such as
  `Güstrow,32,PM2_5,2026-12-08,ZEIT0100,7.318`, oldest first, UTF-8, comma-separated, decimal
  point. There is no unit column and no unit anywhere in the CSV.
- **Hours count 1–24** (`ZEIT0100` … `ZEIT2400`); `ZEIT2400` is returned as 00:00 of the next
  day. Both dates of a request are whole days: `tst=tsp` returns 24 rows.
- **Missing values are `-999`** (`value=None`). A range that reaches into the present is padded
  with `-999` to the end of the day. If the requested range reaches today, the client drops the
  trailing run of missing values (so a real outage at the very end is not reported either); in
  historical ranges every missing hour is kept as `None`.
- **Errors are plain text:** HTTP 400 with `Station nicht gefunden`, `Ungültige Komponente`,
  `Startdatum ist größer als Stopdatum`, `Fehlende Parameter` or
  `Zeitraum zu lang (max. 400 Tage)` raise `ValueError` with that text; HTTP **404** with the
  body `Keine Daten gefunden` returns `[]`, any other 404 raises `httpx2.HTTPStatusError`.
- **Range limit:** exactly 400 days inclusive. 400 days (2025-11-09 to 2026-12-13, 9600 rows)
  were accepted; 401 days were rejected with HTTP 400 `Zeitraum zu lang (max. 400 Tage)`.
- **Stations:** the `<select id="stations">` on `/stationswerte` lists 16: Garz (40), Göhlen
  (29), Gülzow (26), Güstrow (32), Leizen (38), Löcknitz (27), Neubrandenburg-Südstadt (49),
  Neubrandenburg Woldegker Straße (45), Rostock Am Strande (35), Rostock Hohe Düne (43),
  Rostock Holbeinplatz (36), Rostock Stuthof (28), Rostock Warnemünde (34), Schwerin
  Obotritenring West (47), Stralsund Knieperdamm (39), Wismar (42). The page's image map
  has a 17th, Wolgast-Oberwallstr. (46), that is not selectable and is not returned.
- **Components of station 32:** `PM10`, `PM2_5`, `NO2`, `O3`, `NO`, `NOx`, `WIG` (wind speed),
  `TMP` (temperature). Meteorology is therefore available alongside the pollutants. Station 34
  (Rostock Warnemünde) adds `SO2`; station 40 (Garz) has the same eight as station 32.
  `POST /api/stationkomponenten` with the placeholder `komp="0"` that `get_components` sends
  works for all three.
- **Not cached:** `Cache-Control: max-age=0, must-revalidate, private`.
- **Aggregations:** the portal can also return daily/monthly means, daily maxima and 8-hour
  means server-side (`POST /api/stationkomponenten`, field `unit` = `<Auswertung>.<offset>`,
  answer with the data as an escaped Chart.js config in HTML); `canairy` does not use them. The
  CSV endpoint ignores `unit` and always returns hourly values.

## Open questions

Verified on 2026-12-14: the time zone and start-vs-end semantics of the labels (one station,
one component, one July week), the range limit (exactly 400 days) and `komp="0"` in
`get_components` (stations 32, 34, 40). Still open; probe at least 10 s apart:

1. **Time zone on the DST days and for other components.** The grid has exactly 24 labels on
   2026-03-29 and 2026-10-25, which fits fixed CET; check that the values are valid at every
   label, and repeat the UBA comparison for a second station and component.
2. **Earliest data** per station and component (a probe of 2000-01-01 returned 404).
3. **Case sensitivity** of the component code and whether any unit is exposed.
4. **Why the host refused the connections** (rate limit, IP block or outage). Requests sent
   10 s apart were not blocked; the threshold is unknown.
