import json
from types import SimpleNamespace

import pytest

from scripts import kalshi_compact_catalog as catalog


class Response:
    def __init__(self, data):
        self.data = data
        self.content = json.dumps(data).encode()

    def json(self):
        return self.data


class Client:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.params = []

    def get(self, url, params):
        self.params.append(params)
        return Response(next(self.responses))


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(catalog, "ROOT", tmp_path / "compact")
    monkeypatch.setattr(catalog.shutil, "disk_usage", lambda p: SimpleNamespace(free=100 * 1024**3))
    connection = catalog.connect()
    yield connection
    connection.close()


def market(t):
    return {"ticker": t, "event_ticker": "E", "status": "settled", "result": "yes"}


def test_compact_resume_and_raw_pointer(db):
    first = Client([{"markets": [market("S-A")], "cursor": "next"}])
    catalog.collect(db, "/historical/markets", 1, first, {"S": "Sports"})
    assert db.execute("select complete from checkpoints").fetchone()[0] == 0
    assert catalog.read_market(db, "S-A")["ticker"] == "S-A"
    second = Client([{"markets": [market("S-B")], "cursor": ""}])
    catalog.collect(db, "/historical/markets", 1, second, {"S": "Sports"})
    assert second.params[0]["cursor"] == "next"
    assert second.params[0]["mve_filter"] == "exclude"
    assert db.execute("select complete from checkpoints").fetchone()[0] == 1
    assert db.execute("select count(*) from markets").fetchone()[0] == 2


def test_corrupted_raw_page_rejected(db):
    catalog.collect(db, "/markets", 1, Client([{"markets": [market("S-A")], "cursor": ""}]), {})
    path = next((catalog.ROOT / "raw").glob("*.gz"))
    path.write_bytes(b"corrupt")
    with pytest.raises((ValueError, OSError, EOFError)):
        catalog.read_market(db, "S-A")


def test_cursor_cycle_does_not_advance_checkpoint(db):
    catalog.collect(db, "/markets", 1, Client([{"markets": [market("S-A")], "cursor": "x"}]), {})
    with pytest.raises(ValueError, match="cycle"):
        catalog.collect(
            db, "/markets", 1, Client([{"markets": [market("S-B")], "cursor": "x"}]), {}
        )
    assert db.execute("select count(*) from markets").fetchone()[0] == 1
    assert db.execute("select pages from checkpoints").fetchone()[0] == 1


def test_bad_schema_keeps_checkpoint_empty(db):
    with pytest.raises(TypeError):
        catalog.collect(db, "/markets", 1, Client([{"markets": None}]), {})
    assert db.execute("select count(*) from checkpoints").fetchone()[0] == 0


def test_server_timeout_reduces_page_size_without_changing_cursor(db):
    import requests

    class RetryClient:
        def __init__(self):
            self.limits = []

        def get(self, url, params):
            self.limits.append(params["limit"])
            if len(self.limits) == 1:
                response = requests.Response()
                response.status_code = 504
                raise requests.HTTPError(response=response)
            return Response({"markets": [market("S-A")], "cursor": ""})

    client = RetryClient()
    catalog.collect(db, "/markets", 1, client, {})
    assert client.limits == [1000, 100]
    assert db.execute("select complete from checkpoints").fetchone()[0] == 1


def test_authorization_failure_is_not_retried(db):
    import requests

    class ForbiddenClient:
        def get(self, url, params):
            response = requests.Response()
            response.status_code = 403
            raise requests.HTTPError(response=response)

    with pytest.raises(requests.HTTPError):
        catalog.collect(db, "/markets", 1, ForbiddenClient(), {})
    assert db.execute("select count(*) from checkpoints").fetchone()[0] == 0
