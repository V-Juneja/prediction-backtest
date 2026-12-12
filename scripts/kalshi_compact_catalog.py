"""Resumable non-combo catalog. Raw gzip holds payloads; SQLite holds pointers.

Keeps the old archive intact. Per-run request bounds and disk guards prevent an
unbounded crawl; cursor exhaustion, not a page cap, determines completeness.
"""

import argparse
import gzip
import hashlib
import json
import shutil
import sqlite3
import time
from pathlib import Path

import requests

from pp.data.http import PoliteClient
from pp.data.sources.kalshi import BASE

ROOT = Path("data/kalshi_compact")


def connect():
    ROOT.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(ROOT / "catalog.sqlite")
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript("""CREATE TABLE IF NOT EXISTS markets(ticker TEXT PRIMARY KEY,event TEXT,series TEXT,status TEXT,category TEXT,page_hash TEXT,row_index INTEGER);
CREATE INDEX IF NOT EXISTS market_series ON markets(series);
CREATE INDEX IF NOT EXISTS market_event ON markets(event);
CREATE INDEX IF NOT EXISTS market_page ON markets(page_hash,row_index);
CREATE TABLE IF NOT EXISTS pages(hash TEXT PRIMARY KEY,path TEXT,url TEXT,params TEXT,fetched REAL,rows INTEGER);
CREATE TABLE IF NOT EXISTS observations(id INTEGER PRIMARY KEY,page_hash TEXT,url TEXT,params TEXT,fetched REAL);
CREATE TABLE IF NOT EXISTS cursors(endpoint TEXT,cursor TEXT,PRIMARY KEY(endpoint,cursor));
CREATE TABLE IF NOT EXISTS checkpoints(endpoint TEXT PRIMARY KEY,cursor TEXT,complete INTEGER,pages INTEGER);
CREATE TABLE IF NOT EXISTS failures(ts REAL,endpoint TEXT,error TEXT);""")
    return db


def series_categories():
    old = sqlite3.connect("file:data/kalshi_full/catalog.sqlite?mode=ro", uri=True)
    rows = old.execute("SELECT id,payload FROM records WHERE kind='series'").fetchall()
    old.close()
    return {k: json.loads(p).get("category") or "Unclassified" for k, p in rows}


def collect(db, endpoint, pages, client, categories, limit=1000):
    state = db.execute(
        "SELECT cursor,complete,pages FROM checkpoints WHERE endpoint=?", (endpoint,)
    ).fetchone() or (None, 0, 0)
    cursor, complete, total = state
    if complete:
        return
    for _ in range(pages):
        if shutil.disk_usage(ROOT).free < 25 * 1024**3:
            raise RuntimeError("Less than 25 GiB free")
        params = {"limit": limit, "mve_filter": "exclude"}
        if cursor:
            params["cursor"] = cursor
        while True:
            try:
                response = client.get(BASE + endpoint, params=params)
                break
            except requests.HTTPError as exc:
                status = exc.response.status_code if exc.response is not None else None
                if status in (500, 502, 503, 504) and limit > 100:
                    limit = max(100, limit // 10)
                    params["limit"] = limit
                    print(
                        json.dumps(
                            {"endpoint": endpoint, "retry_page_limit": limit, "http_status": status}
                        ),
                        flush=True,
                    )
                else:
                    raise
        doc = response.json()
        rows = doc.get("markets")
        if not isinstance(rows, list):
            raise TypeError("Missing market array")
        nxt = doc.get("cursor") or None
        if nxt and (
            nxt == cursor
            or db.execute(
                "SELECT 1 FROM cursors WHERE endpoint=? AND cursor=?", (endpoint, nxt)
            ).fetchone()
        ):
            raise ValueError("Cursor cycle")
        digest = hashlib.sha256(response.content).hexdigest()
        folder = ROOT / "raw"
        folder.mkdir(exist_ok=True)
        path = folder / (digest + ".json.gz")
        if path.exists():
            existing = gzip.decompress(path.read_bytes())
            if hashlib.sha256(existing).hexdigest() != digest:
                raise ValueError("Existing raw page hash mismatch")
        else:
            with path.open("xb") as f:
                f.write(gzip.compress(response.content, mtime=0))
        with db:
            db.execute(
                "INSERT INTO observations(page_hash,url,params,fetched) VALUES(?,?,?,?)",
                (digest, BASE + endpoint, json.dumps(params, sort_keys=True), time.time()),
            )
            db.execute(
                "INSERT OR IGNORE INTO pages VALUES(?,?,?,?,?,?)",
                (
                    digest,
                    str(path),
                    BASE + endpoint,
                    json.dumps(params, sort_keys=True),
                    time.time(),
                    len(rows),
                ),
            )
            for index, m in enumerate(rows):
                t = m.get("ticker")
                event = m.get("event_ticker")
                if not isinstance(t, str) or not t:
                    raise ValueError("Missing ticker")
                series = m.get("series_ticker") or t.split("-")[0]
                db.execute(
                    "INSERT OR REPLACE INTO markets VALUES(?,?,?,?,?,?,?)",
                    (
                        t,
                        event,
                        series,
                        m.get("status"),
                        categories.get(series, "Unclassified"),
                        digest,
                        index,
                    ),
                )
            total += 1
            if cursor:
                db.execute("INSERT OR IGNORE INTO cursors VALUES(?,?)", (endpoint, cursor))
            db.execute(
                "INSERT OR REPLACE INTO checkpoints VALUES(?,?,?,?)",
                (endpoint, nxt, int(not nxt), total),
            )
        print(
            json.dumps(
                {"endpoint": endpoint, "pages": total, "rows": len(rows), "complete": not nxt}
            ),
            flush=True,
        )
        if not nxt:
            break
        cursor = nxt


def report(db):
    result = {
        "scope": "Non-combo markets exposed by current and historical API; not proof of every contract ever listed",
        "contracts": db.execute("SELECT count(*) FROM markets").fetchone()[0],
        "categories": dict(db.execute("SELECT category,count(*) FROM markets GROUP BY category")),
        "checkpoints": list(db.execute("SELECT * FROM checkpoints")),
        "compressed_bytes": sum(p.stat().st_size for p in (ROOT / "raw").glob("*.gz")),
        "index_bytes": sum(p.stat().st_size for p in ROOT.glob("catalog.sqlite*")),
    }
    out = Path("reports/kalshi/compact_catalog_coverage.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


def read_market(db, ticker):
    row = db.execute(
        "SELECT p.path,m.row_index,m.page_hash FROM markets m JOIN pages p ON m.page_hash=p.hash WHERE m.ticker=?",
        (ticker,),
    ).fetchone()
    if row is None:
        raise KeyError(ticker)
    payload = gzip.decompress(Path(row[0]).read_bytes())
    if hashlib.sha256(payload).hexdigest() != row[2]:
        raise ValueError("Raw page hash mismatch")
    m = json.loads(payload)["markets"][row[1]]
    if m["ticker"] != ticker:
        raise ValueError("Index pointer mismatch")
    return m


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--pages", type=int, default=100)
    p.add_argument("--report-only", action="store_true")
    p.add_argument("--limit", type=int, default=1000)
    p.add_argument("--endpoint", choices=("both", "current", "historical"), default="both")
    a = p.parse_args()
    if not 1 <= a.pages <= 500:
        raise ValueError("pages must be 1..500 per endpoint")
    if not 1 <= a.limit <= 1000:
        raise ValueError("limit must be 1..1000")
    db = connect()
    try:
        if not a.report_only:
            client = PoliteClient(min_interval=0.3)
            categories = series_categories()
            endpoints = {
                "both": ("/historical/markets", "/markets"),
                "historical": ("/historical/markets",),
                "current": ("/markets",),
            }[a.endpoint]
            for endpoint in endpoints:
                try:
                    collect(db, endpoint, a.pages, client, categories, limit=a.limit)
                except Exception as exc:
                    with db:
                        db.execute(
                            "INSERT INTO failures VALUES(?,?,?)", (time.time(), endpoint, str(exc))
                        )
                    raise
    finally:
        report(db)
        db.close()


if __name__ == "__main__":
    main()
