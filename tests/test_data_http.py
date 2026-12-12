from unittest.mock import Mock

import pytest
import requests

from pp.data.http import USER_AGENT, PoliteClient, RobotsDisallowed


def response(status=200, body="", headers=None):
    r = requests.Response()
    r.status_code = status
    r._content = body.encode()
    r.headers.update(headers or {})
    return r


def test_robots_refusal(monkeypatch):
    session = Mock(headers={})
    session.get.return_value = response(body="User-agent: *\nDisallow: /private")
    parser = Mock(url="https://example.invalid/robots.txt")
    parser.can_fetch.return_value = False
    monkeypatch.setattr("pp.data.http.RobotFileParser", Mock(return_value=parser))
    with pytest.raises(RobotsDisallowed):
        PoliteClient(session=session).get("https://example.invalid/private")
    assert session.get.call_count == 1
    parser.can_fetch.assert_called_once_with(USER_AGENT, "https://example.invalid/private")


def test_real_parser_cache_and_rate_retry(monkeypatch):
    sleeps = []
    monkeypatch.setattr("pp.data.http.time.sleep", sleeps.append)
    session = Mock(headers={})
    session.get.side_effect = [
        response(body="User-agent: *\nDisallow: /private"),
        response(429, headers={"Retry-After": "3"}),
        response(body="[]"),
        response(body="[]"),
    ]
    client = PoliteClient(min_interval=0, session=session)
    client.get("https://example.invalid/markets")
    client.get("https://example.invalid/markets")
    assert session.get.call_count == 4
    assert 3 in sleeps
    with pytest.raises(RobotsDisallowed):
        client.get("https://example.invalid/private")
    assert session.get.call_count == 4


@pytest.mark.parametrize("at_robots", [True, False])
def test_403_never_retried(at_robots):
    session = Mock(headers={})
    session.get.side_effect = [response(403)] if at_robots else [response(404), response(403)]
    error = RobotsDisallowed if at_robots else requests.HTTPError
    with pytest.raises(error):
        PoliteClient(min_interval=0, session=session).get("https://example.invalid/markets")
    assert session.get.call_count == (1 if at_robots else 2)


def test_robots_unavailable():
    session = Mock(headers={})
    session.get.side_effect = requests.ConnectionError("offline")
    with pytest.raises(RobotsDisallowed):
        PoliteClient(session=session).get("https://example.invalid/markets")
    assert session.get.call_count == 1


@pytest.mark.network
def test_live_manifold_robots_and_markets():
    r = PoliteClient().get("https://api.manifold.markets/v0/markets", params={"limit": 1})
    assert isinstance(r.json(), list)


def test_retry_after_http_date_and_bounded_retries(monkeypatch):
    from email.utils import formatdate

    sleeps = []
    monkeypatch.setattr("pp.data.http.time.time", lambda: 1000)
    monkeypatch.setattr("pp.data.http.time.sleep", sleeps.append)
    session = Mock(headers={})
    session.get.side_effect = [
        response(404),
        response(503, headers={"Retry-After": formatdate(1010, usegmt=True)}),
        response(503),
    ]
    with pytest.raises(requests.HTTPError):
        PoliteClient(min_interval=0, max_retries=1, session=session).get(
            "https://example.invalid/markets"
        )
    assert 10 in sleeps
    assert session.get.call_count == 3


def test_403_blocks_subsequent_host_access():
    session = Mock(headers={})
    session.get.side_effect = [response(404), response(403)]
    client = PoliteClient(min_interval=0, session=session)
    with pytest.raises(requests.HTTPError):
        client.get("https://example.invalid/markets")
    with pytest.raises(RobotsDisallowed):
        client.get("https://example.invalid/other")
    assert session.get.call_count == 2
