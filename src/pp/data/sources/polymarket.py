"""Offline Gamma/CLOB parsers; automated collection prohibited by reviewed terms."""

import json

import numpy as np
import pandas as pd

from pp.data.schema import market_frame, price_frame


def fetch_markets(store, max_pages=1):
    raise PermissionError("Polymarket collection blocked by terms; see docs/DATA_SOURCES.md")


def fetch_price_history(store, token_id):
    raise PermissionError("Polymarket collection blocked by terms; see docs/DATA_SOURCES.md")


def _array(value):
    return json.loads(value) if isinstance(value, str) else value


def parse_markets(raw_pages):
    rows = []
    for page in raw_pages:
        if isinstance(page, (bytes, str)):
            page = json.loads(page)
        for m in page:
            if _array(m.get("outcomes", [])) != ["Yes", "No"]:
                continue
            prices = [float(p) for p in _array(m.get("outcomePrices", []))]
            events = m.get("events") or [{}]
            tags = m.get("tags") or events[0].get("tags") or [{}]
            rows.append(
                {
                    "contract_id": f"polymarket:{m['id']}",
                    "source": "polymarket",
                    "question": m["question"],
                    "category": str(
                        events[0].get("category")
                        or m.get("category")
                        or tags[0].get("label")
                        or "unknown"
                    ),
                    "event_id": str(events[0]["id"]) if events[0].get("id") is not None else None,
                    "created_ts": m["createdAt"],
                    "scheduled_close_ts": m["endDate"],
                    "resolved_ts": m.get("closedTime"),
                    "outcome": 1.0 if prices == [1, 0] else 0.0 if prices == [0, 1] else np.nan,
                    "rules_text": m.get("description") or "",
                    "url": f"https://polymarket.com/event/{m.get('slug', '')}",
                    "is_real_money": True,
                    "post_volume": float(m.get("volume") or 0),
                    "post_liquidity": float(m.get("liquidity") or 0),
                }
            )
    # Repeated pagination captures must not create duplicate market keys.
    unique = {r["contract_id"]: r for r in rows}
    return market_frame(list(unique.values()))


def yes_token(market):
    if _array(market.get("outcomes", [])) != ["Yes", "No"]:
        raise ValueError("YES token requires outcomes ordered [Yes, No]")
    tokens = _array(market["clobTokenIds"])
    if len(tokens) != 2:
        raise ValueError("binary market requires two tokens")
    return str(tokens[0])


def parse_prices(raw, contract_id=None):
    """Parse an explicitly associated YES-token response, never infer token identity.

    Accept a response with contract_id and history, or pass contract_id separately.
    """
    if isinstance(raw, (bytes, str)):
        raw = json.loads(raw)
    contract_id = contract_id or raw.get("contract_id")
    if not contract_id or not contract_id.startswith("polymarket:"):
        raise ValueError("explicit Polymarket contract_id for YES history required")
    return price_frame(
        [
            (contract_id, pd.to_datetime(p["t"], unit="s", utc=True), p["p"])
            for p in raw.get("history", [])
        ]
    )
