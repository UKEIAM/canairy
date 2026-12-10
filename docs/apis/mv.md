# Mecklenburg-Vorpommern (MV)

| | |
|---|---|
| Module | `canairy.mv` (`MVClient`) |
| Network | Landesamt für Umwelt, Naturschutz und Geologie (LUNG), portal [LUME](https://umweltportal.mv-regierung.de/lung/lume/stationswerte) |
| Source | CSV download endpoint `…/lung/lume/api/download-stationsdaten`, plus scraped HTML for stations and components |
| Coverage | 16 selectable stations, hourly values |

!!! warning "Partly unverified"
    `umweltportal.mv-regierung.de` refused all connections from the development machine from
    about 09:10 UTC on 2026-12-10, after a burst of roughly 25 probing requests (the LUNG's
    main site stayed reachable). The client was built from the responses captured before that
    point, and its live test is skipped. See [Open questions](#open-questions).

!!! warning "Important: time zone and meaning of the labels are assumptions"
    `canairy` assumes the labels are **fixed CET (+01:00) all year** and mark the **end** of
    the hour. Neither was verified. If the labels are local time, **every value from the last
    Sunday of March to the last Sunday of October is one hour off**; if they mark the start of
    the hour, every value is one hour late. Do not combine Mecklenburg-Vorpommern values with
    other sources at hourly precision until [open question 1](#open-questions) is settled. See
    also [Time stamps across the clients](index.md#time-stamps-across-the-clients).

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
is **assumed to mark the end of the hour** (`ZEIT0100` = 01:00 = the hour 00:00–01:00);
this is unverified, see [Open questions](#open-questions).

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
- **Range limit:** 400 days inclusive (2025-11-06 to 2026-12-10) were accepted, 405 were
  rejected; the values in between were not probed.
- **Stations:** the `<select id="stations">` on `/stationswerte` lists 16: Garz (40), Göhlen
  (29), Gülzow (26), Güstrow (32), Leizen (38), Löcknitz (27), Neubrandenburg-Südstadt (49),
  Neubrandenburg Woldegker Straße (45), Rostock Am Strande (35), Rostock Hohe Düne (43),
  Rostock Holbeinplatz (36), Rostock Stuthof (28), Rostock Warnemünde (34), Schwerin
  Obotritenring West (47), Stralsund Knieperdamm (39), Wismar (42). The page's image map
  has a 17th, Wolgast-Oberwallstr. (46), that is not selectable and is not returned.
- **Components of station 32:** `PM10`, `PM2_5`, `NO2`, `O3`, `NO`, `NOx`, `WIG` (wind speed),
  `TMP` (temperature). Meteorology is therefore available alongside the pollutants.
- **Not cached:** `Cache-Control: max-age=0, must-revalidate, private`.
- **Aggregations:** the portal can also return daily/monthly means, daily maxima and 8-hour
  means server-side (`POST /api/stationkomponenten`, field `unit` = `<Auswertung>.<offset>`,
  answer with the data as an escaped Chart.js config in HTML); `canairy` does not use them. The
  CSV endpoint ignores `unit` and always returns hourly values.

## Open questions

Each needs the host to be reachable; probe at least 2 s apart. Until they are settled the
following assumptions are in the code:

1. **Time zone of the labels.** Assumed fixed CET (`CET` in `canairy/mv/_models.py`), because
   2026-03-29 and 2026-10-25 both returned exactly 24 labels `ZEIT0100` … `ZEIT2400`. A local
   clock would have 23 and 25 hours; but the grid might be a placeholder. Check whether the
   values on both days are valid at every label, and compare hour by hour with [UBA](uba.md)
   (Güstrow) in summer; this also settles whether a label marks the start or the end of the
   hour (assumed end, like UBA's own 1–24 notation). **If the labels are local time, every
   value in summer is one hour off.**
2. **Exact range limit** between 400 and 405 days (`MAX_DAYS`).
3. **Earliest data** per station and component (a probe of 2000-01-01 returned 404).
4. **`get_components`** sends `komp="0"` (the menu's placeholder); this was not verified, only
   `komp="PM2_5"` for station 32 was. Check other stations as well.
5. **Case sensitivity** of the component code and whether any unit is exposed.
6. **Why the host refused the connections** (rate limit, IP block or outage) and whether a gentler
   request rate avoids it.
