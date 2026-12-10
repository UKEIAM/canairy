import itertools
from datetime import datetime
from pathlib import Path

import pytest

from canairy.by._models import (
    TZ,
    Component,
    Station,
    Value,
    parse_components,
    parse_csv,
    parse_stations,
)

DATA = Path(__file__).parent / "data"


def read(name: str) -> str:
    return (DATA / name).read_text(encoding="utf-8")


def test_parse_stations():
    stations = parse_stations(read("index.htm"))
    assert len(stations) == 53
    assert Station(id=102, name="Burghausen, Marktler Straße") in stations
    assert not any("|" in s.name for s in stations)


def test_parse_csv_newest_first():
    values = parse_csv(read("csv_607_172.csv"), 607, 172)
    assert len(values) == 48
    assert values[0] == Value(
        datetime=datetime(2026, 12, 10, 10, tzinfo=TZ),
        station=607,
        component=172,
        value=15.0,
    )
    assert [v.value for v in values[1:3]] == [20.0, 16.0]
    stamps = [v.datetime for v in values]
    assert stamps == sorted(stamps, reverse=True)


def test_missing_marker_is_none():
    (value,) = parse_csv("11.09.2026;22:00;-\n", 607, 172)
    assert value.value is None


def test_spring_dst_day_parses():
    text = "29.03.2026;03:00;5\n29.03.2026;01:00;3\n"
    values = parse_csv(text, 607, 172)
    assert [v.datetime.isoformat() for v in values] == [
        "2026-03-29T03:00:00+02:00",
        "2026-03-29T01:00:00+01:00",
    ]


def test_repeated_autumn_label_maps_to_distinct_instants():
    # Newest first: the first of two identical labels is the later hour (CET).
    text = (
        "25.10.2026;03:00;5\n25.10.2026;02:00;4\n25.10.2026;02:00;9\n"
        "25.10.2026;01:00;3\n"
    )
    values = parse_csv(text, 607, 172)
    assert [v.datetime.isoformat() for v in values] == [
        "2026-10-25T03:00:00+01:00",
        "2026-10-25T02:00:00+01:00",
        "2026-10-25T02:00:00+02:00",
        "2026-10-25T01:00:00+02:00",
    ]
    assert [v.value for v in values] == [5.0, 4.0, 9.0, 3.0]


def test_repeated_autumn_hours_stay_distinct_when_hashed_and_sorted():
    # Datetimes in one ZoneInfo compare by wall clock and ignore fold, so the two
    # hours would collide in sets and dict keys unless the offsets are fixed.
    text = (
        "25.10.2026;03:00;5\n25.10.2026;02:00;4\n25.10.2026;02:00;9\n"
        "25.10.2026;01:00;3\n"
    )
    values = parse_csv(text, 607, 172)
    stamps = [v.datetime for v in values]
    assert len(set(stamps)) == 4
    assert len({v.datetime: v.value for v in values}) == 4
    by_time = sorted(values, key=lambda v: v.datetime)
    assert [v.value for v in by_time] == [3.0, 9.0, 4.0, 5.0]
    utc = [t.timestamp() for t in stamps]
    assert all(a - b == 3600 for a, b in itertools.pairwise(utc))


def test_parse_components_includes_current_and_skips_unavailable():
    components = parse_components(read("detail_607.html"), 607, 172)
    assert [c.code for c in components] == [130, 172, 180]
    names = {c.code: c.name for c in components}
    assert names[172] == "Stickstoffdioxid NO2"
    assert names[130] == "Feinstaub PM2,5"
    assert names[180] == "Ozon O3"


def test_parse_components_other_station():
    components = parse_components(read("detail_102.html"), 102, 172)
    assert components == [
        Component(code=132, name="Feinstaub PM10"),
        Component(code=172, name="Stickstoffdioxid NO2"),
        Component(code=180, name="Ozon O3"),
    ]


def test_parse_csv_rejects_html():
    with pytest.raises(ValueError, match="CSV"):
        parse_csv("<!doctype html>\n<html lang=\"de\">\n", 607, 111)
