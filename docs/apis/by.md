# Bayern (BY)

| | |
|---|---|
| Module | `canairy.by` (`BYClient`) |
| Network | [Lufthygienisches Landesüberwachungssystem Bayern](https://www.lfu.bayern.de/luft/immissionsmessungen/messwerte/stationen/index.htm) (LÜB), Bayerisches Landesamt für Umwelt (LfU) |
| Source | static CSV files per station × component, plus the public station pages |
| Coverage | 53 stations, hourly values of the **last 48 hours only** |

Bayern has no API. The LfU publishes one CSV file per station and component with the last
48 hourly means, and the station pages list which components a station measures.
`BYClient` scrapes the station list and component navigation from the pages and reads the
CSV files.

!!! warning "Important: the time zone of the labels is unverified"
    `canairy` assumes the labels are Berlin local time (CET/CEST). If the LfU uses fixed CET
    instead, **every value from the last Sunday of March to the last Sunday of October is one
    hour off.** Only winter data could be checked against [UBA](uba.md) (labels mark the end of
    the hour); a check in the summer half-year is still outstanding. Until then, do not combine
    Bayern values from that period with other sources at hourly precision. See
    [Findings](#findings-and-limitations) and [Time stamps across the clients](index.md#time-stamps-across-the-clients).

## Usage

```python
from canairy.by import BYClient

by = BYClient()
stations = by.get_stations()                  # 53 stations
print(stations[0])                            # id=116 name='Andechs, Rothenfeld'

for c in by.get_components(607):              # Kleinwallstadt, Hofstetter Straße
    print(c.code, c.name)
# 130 Feinstaub PM2,5
# 172 Stickstoffdioxid NO2
# 180 Ozon O3

values = by.get_values(607, 172)              # newest first, last 48 hours
print(values[0].datetime, values[0].value)    # 2026-12-10 10:00:00+01:00 15.0
```

| Model | Content |
|---|---|
| `BYStation` | `id` (the station number, e.g. 607), `name` (`"Burghausen, Marktler Straße"`) |
| `BYComponent` | `code` (130 …), `name` (German, with the formula: `Stickstoffdioxid NO2`) |
| `BYValue` | `datetime`, `station`, `component`, `value` (`None` if missing) |

`get_values` raises `ValueError` if the station does not measure the component (the server
answers 404 with an HTML page).

### Components

The codes are the same at all stations (checked on all 53 station pages):

| Code | Component |
|---|---|
| 130 | PM2.5 |
| 132 | PM10 |
| 172 | NO₂ |
| 180 | O₃ |

Not every station measures all four: 9 stations have four, 22 three, 18 two and 4 one.
Unavailable components appear as disabled buttons without a code and are skipped.

## Findings and limitations

- **48 hours only.** Poll at least every two days to build longer series.
- **No metadata** beyond id and name. The map on the index page uses pixel coordinates, not
  geographic ones, and the station pages offer no EU code, so stations cannot be matched to
  UBA by code; match them by name (for example `Burghausen, Marktler Straße` is UBA
  `DEBY012` Burghausen/Marktler Straße).
- **Station pages redirect** (`…/detail/607` → `…/detail/607/172`) to the first available
  component; `get_components` follows the redirect and reads the current component from the URL.
- **CSV layout:** no header, rows `10.12.2026;09:00;9`, **newest first**, `;`-separated, decimal
  point, `-` for a missing value, ASCII. Values were integers in all files seen.
- **Time stamps mark the end of the hour.** Checked against [UBA](uba.md) on 2026-12-10 for
  Burghausen (BY 102, UBA `DEBY012`): NO₂ 47 of 47 and O₃ 46 of 47 values are equal when a BY
  label `t` is compared with the UBA hour starting at `t − 1 h`.
- **Time zone: unverified, and it matters.** In winter Berlin time and UBA's fixed CET coincide,
  so the 48-hour window of 2026-12-10 cannot tell them apart; a window from the summer half
  (a check against UBA, as above) would, and none was possible yet. `canairy` assumes Berlin
  local time. **If the labels are fixed CET instead, every value from late March to late
  October is one hour off.** Consequences of the assumption on the DST days:
    - Autumn: a local label appears twice. The client reads the first of the two identical
      labels (the file is newest first) as the later hour (CET, `+01:00`) and the second as
      the earlier one (CEST, `+02:00`). Every `datetime` carries a fixed offset (not a
      `ZoneInfo`), so the two hours stay distinct in sets, dict keys and sorting; datetimes in
      one `ZoneInfo` compare by wall clock and ignore `fold`.
    - Spring: the label `02:00` does not exist locally. If it ever shows up, the labels are
      CET and the assumption is wrong; the client does not detect this.
- **Update window.** The page states "Messergebnisse zwischen 6 und 21 Uhr werden stündlich
  aktualisiert": outside these hours the files are not updated hourly, so the latency at night
  is higher than during the day. It also says unchecked data are shown.
- **Errors:** an unknown station/component combination answers 404 with an HTML error page
  (`ValueError`); other HTTP errors raise `httpx2.HTTPStatusError`.
- **Caching:** the CSV files carry `ETag` and `Last-Modified` but no `Cache-Control`, so the
  cache applies heuristic freshness of 10 % of the file's age since `Last-Modified` (at most a
  week). A file updated minutes ago is reused for a few minutes; after the nightly pause or for
  a station that stopped reporting it can be reused for hours or days. Pass `cache=False` to the client to always query the server (see
  [Disabling the cache](../http.md#disabling-the-cache)).
