from datetime import date, timedelta

import pytest

from canairy.mv import MVClient, MVComponent, MVStation, MVValue

# Written while umweltportal.mv-regierung.de refused all connections (2026-12-10),
# so these tests have never run. Remove this marker after the first green run
# and settle the open questions listed in docs/apis/mv.md.
pytestmark = pytest.mark.skip(reason="never run: host was unreachable when written")


@pytest.fixture(scope="module")
def client() -> MVClient:
    return MVClient()


def test_get_stations(client):
    stations = client.get_stations()
    assert len(stations) == 16
    assert all(isinstance(s, MVStation) for s in stations)
    assert (32, "Güstrow") in {(s.id, s.name) for s in stations}


def test_get_components(client):
    components = client.get_components(32)
    assert all(isinstance(c, MVComponent) for c in components)
    assert "PM2_5" in {c.code for c in components}


def test_get_hourly(client):
    today = date.today()
    values = client.get_hourly(32, "PM2_5", today - timedelta(days=2), today)
    assert values and all(isinstance(v, MVValue) and v.datetime.tzinfo for v in values)
    stamps = [v.datetime for v in values]
    assert stamps == sorted(set(stamps))
    assert values[-1].value is not None  # trailing padding is dropped


def test_unknown_component_raises(client):
    with pytest.raises(ValueError, match="Komponente"):
        client.get_hourly(32, "XYZ", date.today() - timedelta(days=1), date.today())
