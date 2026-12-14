import pytest

from canairy.be import BEClient
from canairy.by import BYClient
from canairy.hb import HBClient
from canairy.hh import HHClient
from canairy.mv import MVClient
from canairy.ni import NIClient
from canairy.nrw import NRWClient
from canairy.uba import UBAClient

CLIENTS = [
    HHClient,
    BEClient,
    BYClient,
    HBClient,
    MVClient,
    NIClient,
    NRWClient,
    UBAClient,
]
URL = "https://example.org/x"


@pytest.fixture(params=CLIENTS, ids=lambda cls: cls.__name__)
def client_cls(request):
    return request.param


def test_cache_false_reaches_server_every_time(client_cls, serve):
    calls = serve()
    client = client_cls(cache=False)
    client._client.get(URL)
    client._client.get(URL)
    assert len(calls) == 2
    assert all(c.headers["cache-control"] == "no-cache" for c in calls)


def test_default_is_cached(client_cls, serve):
    calls = serve()
    client = client_cls()
    client._client.get(URL)
    client._client.get(URL)
    assert len(calls) == 1


def test_cache_is_keyword_only(client_cls):
    with pytest.raises(TypeError):
        client_cls(False)
