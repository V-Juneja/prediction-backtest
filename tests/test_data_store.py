import gzip
import hashlib
import json

import pytest

from pp.data.store import RawStore


def test_raw_immutable(tmp_path):
    store = RawStore(tmp_path)
    payload = b'{"synthetic": true}'
    meta = {
        "url": "https://example.invalid/markets",
        "params": {"limit": 1},
        "fetched_at": "2024-01-01T00:00:00Z",
    }
    path = store.write_raw("fixture", "page", payload, meta)
    assert path == tmp_path / "fixture/20240101/page.json.gz"
    sidecar = json.loads(path.with_suffix("").with_suffix(".meta.json").read_text())
    assert sidecar["sha256"] == hashlib.sha256(payload).hexdigest()
    assert sidecar["fetched_at"] == "2024-01-01T00:00:00+00:00"
    with pytest.raises(FileExistsError):
        store.write_raw("fixture", "page", b"changed", meta)
    assert list(store.iter_raw("fixture")) == [payload]
    path.write_bytes(b"tampered")
    with pytest.raises(gzip.BadGzipFile):
        list(store.iter_raw("fixture"))


def test_paths_and_metadata(tmp_path):
    store = RawStore(tmp_path)
    with pytest.raises(ValueError):
        store.write_raw("../escape", "page", b"[]", {"url": "none"})
    with pytest.raises(ValueError):
        store.write_raw("fixture", "page", b"[]", {"url": "none", "fetched_at": "2024-01-01"})
