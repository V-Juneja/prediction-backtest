"""Read-only HTTP with fail-closed robots checks, pacing and bounded retries."""

import logging
import time
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import requests

USER_AGENT = "prediction-portfolio-research/0.1"
logger = logging.getLogger(__name__)


class RobotsDisallowed(RuntimeError):
    pass


class PoliteClient:
    def __init__(self, min_interval=0.2, max_retries=3, session=None):
        if max_retries < 0:
            raise ValueError("max_retries must be nonnegative")
        intervals = min_interval.values() if isinstance(min_interval, dict) else [min_interval]
        if any(x < 0 for x in intervals):
            raise ValueError("min_interval must be nonnegative")
        self.session = session or requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT})
        self.min_interval = min_interval
        self.max_retries = max_retries
        self._robots = {}
        self._last = {}
        self._blocked = set()

    def _request(self, url, params=None):
        host = urlsplit(url).netloc
        if host in self._blocked:
            raise RobotsDisallowed(f"host blocked after HTTP 403: {host}")
        interval = (
            self.min_interval.get(host, 0.2)
            if isinstance(self.min_interval, dict)
            else self.min_interval
        )
        for attempt in range(self.max_retries + 1):
            time.sleep(max(0, self._last.get(host, 0) + interval - time.monotonic()))
            self._last[host] = time.monotonic()
            response = self.session.get(url, params=params, timeout=30, allow_redirects=False)
            if response.status_code == 403:
                self._blocked.add(host)
                logger.error("HTTP 403: stopping access to %s", host)
                response.raise_for_status()
            # Redirects require a new robots decision and are not followed implicitly.
            if 300 <= response.status_code < 400:
                raise requests.HTTPError("redirect refused; check destination terms/robots")
            if response.status_code == 429 or 500 <= response.status_code < 600:
                if attempt == self.max_retries:
                    response.raise_for_status()
                delay = 2**attempt
                retry = response.headers.get("Retry-After")
                if retry:
                    try:
                        delay = max(delay, float(retry))
                    except ValueError:
                        delay = max(delay, parsedate_to_datetime(retry).timestamp() - time.time())
                time.sleep(max(0, delay))
                continue
            return response
        raise AssertionError("unreachable")

    def get(self, url, params=None):
        parts = urlsplit(url)
        if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
            raise ValueError("only credential-free HTTPS URLs are allowed")
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._robots:
            robot = RobotFileParser(origin + "/robots.txt")
            try:
                response = self._request(robot.url)
                if response.status_code in (404, 410):
                    robot.parse([])
                elif response.status_code in (401, 403):
                    raise RobotsDisallowed(f"robots access forbidden: {origin}")
                else:
                    response.raise_for_status()
                    content_type = response.headers.get("Content-Type", "").lower()
                    if "html" in content_type:
                        raise RobotsDisallowed(f"unexpected robots HTML: {origin}")
                    robot.parse(response.text.splitlines())
            except requests.RequestException as exc:
                raise RobotsDisallowed(f"cannot verify robots: {origin}") from exc
            self._robots[origin] = robot
        target = requests.Request("GET", url, params=params).prepare().url
        if not self._robots[origin].can_fetch(USER_AGENT, target):
            raise RobotsDisallowed(f"robots disallows: {url}")
        response = self._request(url, params=params)
        response.raise_for_status()
        return response
