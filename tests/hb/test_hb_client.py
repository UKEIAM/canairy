from datetime import datetime, timedelta

import pytest

from canairy.hb import HBClient, HBStation, HBValue


@pytest.fixture(scope="module")
def client() -> HBClient:
    return HBClient()


def test_get_stations(client):
    stations = client.get_stations()
    assert all(isinstance(s, HBStation) for s in stations)
    assert "DEHB001" in {s.code for s in stations}


def test_get_data(client):
    now = datetime.now().astimezone()
    values = client.get_data("DEHB001", now - timedelta(hours=6), now)
    assert values and all(isinstance(v, HBValue) for v in values)
    assert all(v.station == "DEHB001" and v.datetime.tzinfo for v in values)
    stamps = [v.datetime for v in values]
    assert stamps == sorted(stamps)


def test_get_meteorology(client):
    now = datetime.now().astimezone()
    values = client.get_data(
        "DEHB013", now - timedelta(hours=6), now, group="meteorology"
    )
    assert "Windgeschwindigkeit" in {v.component for v in values}


def test_long_range_is_not_truncated(client):
    # The API silently shortens hourly ranges to 365 days.
    end = datetime.now().astimezone() - timedelta(days=1)
    start = end - timedelta(days=500)
    values = client.get_data("DEHB001", start, end)
    first = min(v.datetime for v in values)
    assert first - start < timedelta(days=5)


def test_daily_range_keeps_the_first_day(client):
    values = client.get_data(
        "DEHB001", datetime(2024, 1, 1, 14), datetime(2024, 1, 5, 20), period="24h"
    )
    days = sorted({v.datetime.date().isoformat() for v in values})
    assert days == [f"2024-01-0{d}" for d in range(1, 6)]
