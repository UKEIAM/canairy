import pytest

from canairy.by import BYClient, BYComponent, BYStation, BYValue


@pytest.fixture(scope="module")
def client() -> BYClient:
    return BYClient()


def test_get_stations(client):
    stations = client.get_stations()
    assert len(stations) >= 40
    assert all(isinstance(s, BYStation) for s in stations)
    assert 607 in {s.id for s in stations}


def test_get_components(client):
    components = client.get_components(607)
    assert all(isinstance(c, BYComponent) for c in components)
    assert {172, 180} <= {c.code for c in components}


def test_get_values(client):
    values = client.get_values(607, 172)
    assert 40 <= len(values) <= 50
    assert all(isinstance(v, BYValue) and v.datetime.tzinfo for v in values)
    stamps = [v.datetime for v in values]
    assert stamps == sorted(stamps, reverse=True) and len(set(stamps)) == len(stamps)


def test_unknown_component_raises(client):
    with pytest.raises(ValueError, match="999"):
        client.get_values(607, 999)
