"""Immutable compressed response bytes with verified provenance sidecars."""

import gzip
import hashlib
import json
import re
from pathlib import Path

import pandas as pd


def safe_component(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise ValueError("path component must contain only letters, digits, _ or -")
    return value


class RawStore:
    def __init__(self, root="data/raw"):
        self.root = Path(root)

    def write_raw(self, source, name, payload_bytes, meta):
        source, name = safe_component(source), safe_component(name)
        fetched = pd.Timestamp(meta.get("fetched_at", pd.Timestamp.now(tz="UTC")))
        if fetched.tzinfo is None:
            raise ValueError("fetched_at must be timezone-aware")
        fetched = fetched.tz_convert("UTC")
        metadata = dict(
            meta,
            fetched_at=fetched.isoformat(),
            url=meta["url"],
            params=meta.get("params", {}),
            sha256=hashlib.sha256(payload_bytes).hexdigest(),
        )
        sidecar_bytes = json.dumps(metadata, sort_keys=True, indent=2).encode()
        folder = self.root / source / fetched.strftime("%Y%m%d")
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{name}.json.gz"
        sidecar = path.with_suffix("").with_suffix(".meta.json")
        # Sidecar is the exclusive reservation: concurrent writers cannot overwrite.
        with sidecar.open("xb") as f:
            try:
                with path.open("xb") as raw:
                    raw.write(gzip.compress(payload_bytes, mtime=0))
            except FileExistsError:
                sidecar.unlink()
                raise
            f.write(sidecar_bytes)
        return path

    def iter_records(self, source):
        for path in sorted((self.root / safe_component(source)).glob("*/*.json.gz")):
            meta = json.loads(path.with_suffix("").with_suffix(".meta.json").read_text())
            payload = gzip.decompress(path.read_bytes())
            if hashlib.sha256(payload).hexdigest() != meta["sha256"]:
                raise ValueError(f"raw hash mismatch: {path}")
            yield payload, meta

    def iter_raw(self, source):
        for payload, _ in self.iter_records(source):
            yield payload
