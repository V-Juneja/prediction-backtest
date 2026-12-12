"""Public read-only API for personal/non-commercial research; see source terms."""

import json
from uuid import uuid4

import pandas as pd

from pp.data.http import PoliteClient
from pp.data.schema import market_frame, price_frame

BASE = "https://api.manifold.markets/v0"


def _fetch_pages(store, endpoint, params, max_pages, client, max_items=None):
    if max_pages < 1:
        raise ValueError("max_pages must be positive")
    client = client or PoliteClient()
    result = []
    seen = set()
    for _ in range(max_pages):
        if max_items is not None:
            params = dict(params, limit=min(params["limit"], max_items - len(result)))
        response = client.get(f"{BASE}/{endpoint}", params=params)
        store.write_raw(
            "manifold",
            f"{endpoint}-{uuid4().hex}",
            response.content,
            {"url": f"{BASE}/{endpoint}", "params": dict(params)},
        )
        page = response.json()
        if not isinstance(page, list):
            raise ValueError("expected API list")  # noqa: TRY004 - invalid response schema
        result.extend(page)
        if (
            not page
            or len(page) < params["limit"]
            or (max_items is not None and len(result) >= max_items)
        ):
            break
        cursor = page[-1]["id"]
        if cursor in seen:
            raise ValueError("pagination cursor did not advance")
        seen.add(cursor)
        params = dict(params, before=cursor)
    return result


def fetch_markets(store, max_pages=1, max_contracts=None, client=None):
    if max_contracts is not None and max_contracts < 1:
        raise ValueError("max_contracts must be positive")
    limit = min(1000, max_contracts) if max_contracts else 1000
    # max_contracts limits downloaded markets, not only retained binary resolutions.
    pages = min(max_pages, (max_contracts + limit - 1) // limit) if max_contracts else max_pages
    return _fetch_pages(store, "markets", {"limit": limit}, pages, client, max_contracts)[
        :max_contracts
    ]


def fetch_bets(store, contract_id, max_pages=1, client=None):
    return _fetch_pages(
        store, "bets", {"contractId": contract_id, "limit": 1000}, max_pages, client
    )


def parse_markets(raw_pages):
    rows = {}
    for page in raw_pages:
        if isinstance(page, (bytes, str)):
            page = json.loads(page)
        for m in page:
            if (
                m.get("outcomeType") != "BINARY"
                or not m.get("isResolved")
                or m.get("resolution") not in {"YES", "NO"}
            ):
                continue
            # Missing close times cannot support scheduled-close snapshots.
            if m.get("closeTime") is None:
                continue
            description = m.get("description") or ""
            if not isinstance(description, str):
                description = json.dumps(description, sort_keys=True)
            rows[m["id"]] = {
                "contract_id": f"manifold:{m['id']}",
                "source": "manifold",
                "question": m["question"],
                "category": (m.get("groupSlugs") or ["unknown"])[0],
                "event_id": None,
                "created_ts": pd.to_datetime(m["createdTime"], unit="ms", utc=True),
                "scheduled_close_ts": pd.to_datetime(m["closeTime"], unit="ms", utc=True),
                "resolved_ts": pd.to_datetime(m.get("resolutionTime"), unit="ms", utc=True),
                "outcome": float(m["resolution"] == "YES"),
                "rules_text": description,
                "url": m.get("url") or "",
                "is_real_money": False,
            }
    return market_frame(list(rows.values()))


def parse_prices(raw_pages):
    bets = {}
    for page in raw_pages:
        if isinstance(page, (bytes, str)):
            page = json.loads(page)
        for bet in page:
            if (
                bet.get("probAfter") is None
                or bet.get("limitProb") is not None
                or bet.get("isRedemption")
            ):
                continue
            bets[bet["id"]] = bet
    return price_frame(
        [
            (
                f"manifold:{b['contractId']}",
                pd.to_datetime(b["createdTime"], unit="ms", utc=True),
                b["probAfter"],
            )
            for _, b in sorted(bets.items())
        ]
    )
