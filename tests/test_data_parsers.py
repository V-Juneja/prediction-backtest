import json
from pathlib import Path

import pandas as pd
import pytest

from pp.data.sources import manifold, polymarket

FIXTURES = Path(__file__).parent / "fixtures"


def test_polymarket():
    raw = (FIXTURES / "polymarket.json").read_bytes()
    m = polymarket.parse_markets([raw])
    assert m.contract_id.tolist() == [
        "polymarket:fixture-1",
        "polymarket:fixture-2",
        "polymarket:unresolved",
    ]
    assert m.outcome[:2].tolist() == [1, 0]
    assert pd.isna(m.outcome.iloc[2])
    assert m.category.iloc[0] == "fixture"
    assert m.event_id.iloc[0] == "e1"
    assert m.post_volume.iloc[0] == 10000
    assert m.is_real_money.all()
    assert polymarket.yes_token(json.loads(raw)[0]) == "yes-token"
    p = polymarket.parse_prices((FIXTURES / "polymarket_history.json").read_bytes())
    assert p.price_yes.tolist() == [0.6, 0.7]
    assert p.ts.iloc[0] == pd.Timestamp("2024-01-01T01:00:00Z")
    with pytest.raises(ValueError):
        polymarket.yes_token({"outcomes": ["No", "Yes"]})
    with pytest.raises(PermissionError):
        polymarket.fetch_markets(None, 2)
    with pytest.raises(PermissionError):
        polymarket.fetch_price_history(None, "token")


def test_manifold():
    m = manifold.parse_markets([(FIXTURES / "manifold.json").read_bytes()])
    assert m.contract_id.tolist() == ["manifold:m1", "manifold:m2"]
    assert m.outcome.tolist() == [1, 0]
    assert not m.is_real_money.any()
    assert m.created_ts.iloc[0] == pd.Timestamp("2024-01-01T00:00:00Z")
    p = manifold.parse_prices([(FIXTURES / "manifold_bets.json").read_bytes()])
    assert p.price_yes.tolist() == [0.6, 0.7]
    assert p.ts.iloc[0] == pd.Timestamp("2024-01-01T01:00:00Z")


def test_empty_parsers():
    assert polymarket.parse_markets([]).empty
    assert manifold.parse_markets([]).empty
    assert manifold.parse_prices([]).empty


def test_manifold_fetch_paginates_raw_only(tmp_path):
    from unittest.mock import Mock

    from pp.data.store import RawStore

    store = RawStore(tmp_path)
    client = Mock()
    responses = []
    for page in [
        [{"id": f"page1-{i}"} for i in range(1000)],
        [{"id": f"page2-{i}"} for i in range(5)],
    ]:
        r = Mock(content=json.dumps(page).encode())
        r.json.return_value = page
        responses.append(r)
    client.get.side_effect = responses
    rows = manifold.fetch_markets(store, max_pages=10, max_contracts=1005, client=client)
    assert len(rows) == 1005
    assert client.get.call_count == 2
    assert client.get.call_args.kwargs["params"] == {"limit": 5, "before": "page1-999"}
    records = list(store.iter_records("manifold"))
    assert len(records) == 2
    assert sorted(meta["params"]["limit"] for _, meta in records) == [5, 1000]


def test_bets_pagination_passes_contract(tmp_path):
    from unittest.mock import Mock

    from pp.data.store import RawStore

    client = Mock()
    page = [{"id": f"bet{i}"} for i in range(1000)]
    r1, r2 = Mock(content=json.dumps(page).encode()), Mock(content=b"[]")
    r1.json.return_value, r2.json.return_value = page, []
    client.get.side_effect = [r1, r2]
    result = manifold.fetch_bets(RawStore(tmp_path), "m1", max_pages=2, client=client)
    assert len(result) == 1000
    assert client.get.call_args.kwargs["params"] == {
        "contractId": "m1",
        "limit": 1000,
        "before": "bet999",
    }
