"""Integration tests against the real EEA downloads API (network required)."""

from datetime import UTC, datetime

import pytest

from canairy.eea import EEAClient, EEAFileRef

COLLECTED = {"NO", "NO2", "PM10", "PM2.5", "O3", "SO2", "CO"}


@pytest.fixture(scope="module")
def client():
    return EEAClient(cache=False)


@pytest.fixture(scope="module")
def no2_files(client) -> list[EEAFileRef]:
    return client.get_file_urls(["DE"], ["NO2"], 1)


def test_get_pollutants_contains_collected_ones(client):
    notations = {p.notation for p in client.get_pollutants()}
    assert COLLECTED <= notations


def test_get_file_urls_de_no2_has_hundreds_of_files(no2_files):
    assert len(no2_files) >= 300
    assert all(f.country == "DE" and f.pollutant == "NO2" for f in no2_files)
    assert any(f.station == "DEBB021" for f in no2_files)


def test_read_file_twice_second_is_not_modified(client, no2_files):
    url = next(f.url for f in no2_files if f.station == "DEBB021")
    first = client.read_file(url)
    assert first.modified is True
    assert first.etag is not None
    assert first.observations
    second = client.read_file(url, etag=first.etag, last_modified=first.last_modified)
    assert second.modified is False
    assert second.observations == []
    assert second.etag == first.etag


def test_read_file_marks_placeholders(client, no2_files):
    url = next(f.url for f in no2_files if f.station == "DEBB021")
    observations = client.read_file(url).observations
    for obs in observations:
        assert obs.is_placeholder == (obs.validity == -1 and obs.value is None)
    real = [o for o in observations if not o.is_placeholder and o.value is not None]
    assert real
    # Placeholders pad the rest of the current day; real values are older.
    assert real[-1].end <= datetime.now(UTC)
