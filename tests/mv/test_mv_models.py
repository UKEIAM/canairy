import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from canairy.mv._models import (
    CET,
    Component,
    Station,
    Value,
    parse_components,
    parse_csv,
    parse_stations,
    trim_trailing_missing,
)

DATA = Path(__file__).parent / "data"
HEADER = "Stationsname,StationsID,Komponente,Datum,Zeit,Wert\n"


def row(zeit: str, wert: str, datum: str = "2026-12-10") -> str:
    return f"Güstrow,32,PM2_5,{datum},{zeit},{wert}\n"


def test_cet_is_a_fixed_plus_one_offset():
    assert CET == timezone(timedelta(hours=1))


def test_parse_stations():
    stations = parse_stations((DATA / "stationswerte.html").read_text(encoding="utf-8"))
    assert len(stations) == 16
    assert Station(id=32, name="Güstrow") in stations
    assert 0 not in {s.id for s in stations}


def test_parse_components():
    answer = json.loads((DATA / "stationkomponenten.json").read_text(encoding="utf-8"))
    components = parse_components(answer)
    assert [c.code for c in components] == [
        "PM10", "PM2_5", "NO2", "O3", "NO", "NOx", "WIG", "TMP",
    ]
    assert Component(code="PM2_5", name="PM2.5") in components


def test_parse_csv_fixture():
    values = parse_csv((DATA / "guestrow_pm2_5.csv").read_text(encoding="utf-8"))
    assert values[0] == Value(
        station=32,
        component="PM2_5",
        datetime=datetime(2026, 12, 8, 1, tzinfo=CET),
        value=7.318,
    )
    assert [v.value for v in values][-1] == 3.359


def test_hour_24_is_next_day_midnight():
    values = parse_csv(
        HEADER + row("ZEIT0100", "7.318", "2026-12-08") + row("ZEIT2400", "3.0", "2026-12-08")
    )
    assert values[0].datetime == datetime(2026, 12, 8, 1, tzinfo=CET)
    assert values[1].datetime == datetime(2026, 12, 9, 0, tzinfo=CET)


PADDED = (
    HEADER
    + row("ZEIT0800", "1.5")
    + row("ZEIT0900", "-999")
    + row("ZEIT1000", "2.0")
    + row("ZEIT1100", "-999")
    + row("ZEIT1200", "-999")
)


def test_parse_csv_keeps_missing_values():
    assert [v.value for v in parse_csv(PADDED)] == [1.5, None, 2.0, None, None]


def test_trim_trailing_missing_drops_only_the_trailing_run():
    assert [v.value for v in trim_trailing_missing(parse_csv(PADDED))] == [1.5, None, 2.0]


def test_trim_trailing_missing_all_missing_returns_empty():
    text = HEADER + row("ZEIT0100", "-999") + row("ZEIT0200", "-999")
    assert trim_trailing_missing(parse_csv(text)) == []


def test_header_only_returns_empty():
    assert parse_csv(HEADER) == []
