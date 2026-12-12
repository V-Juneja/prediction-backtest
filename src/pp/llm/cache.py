"""Content-addressed immutable responses; authentication is never part of a request."""

import hashlib
import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path


def canonical(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


class ResponseCache:
    def __init__(self, dir="data/cache/jev"):
        self.dir = Path(dir)

    @staticmethod
    def key(request):
        return hashlib.sha256(canonical(request).encode()).hexdigest()

    def get(self, request):
        path = self.dir / f"{self.key(request)}.json"
        if not path.exists():
            return None
        entry = json.loads(path.read_text())
        if entry["request"] != request:
            raise ValueError("cache request mismatch")
        return entry

    def put(self, request, response, cost_usd=0):
        self.dir.mkdir(parents=True, exist_ok=True)
        entry = {
            "request": request,
            "response": response,
            "fetched_at": datetime.now(UTC).isoformat(),
            "cost_usd": cost_usd,
            "model_version": request["model_version"],
        }
        # Publish a complete file atomically without overwriting an existing entry.
        fd, name = tempfile.mkstemp(dir=self.dir)
        try:
            with os.fdopen(fd, "w") as stream:
                stream.write(canonical(entry))
                stream.flush()
                os.fsync(stream.fileno())
            os.link(name, self.dir / f"{self.key(request)}.json")
        finally:
            os.unlink(name)
        return entry
