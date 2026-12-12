"""Default tests cannot accidentally make real HTTP requests."""

import pytest
import requests


@pytest.fixture(autouse=True)
def disable_unmarked_network(request, monkeypatch):
    if request.node.get_closest_marker("network") is None:

        def forbidden(*args, **kwargs):
            raise AssertionError("network calls require @pytest.mark.network")

        monkeypatch.setattr(requests.sessions.Session, "request", forbidden)
