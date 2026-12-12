import json
from unittest.mock import Mock

import pytest

from pp.data.sources import kalshi


def response(obj):
    r = Mock(); r.json.return_value = obj; r.content = json.dumps(obj).encode(); return r


def test_fetch_records_pages_and_truncation(tmp_path):
    from pp.data.store import RawStore
    client = Mock()
    client.get.side_effect = [response({'market_settled_ts':'2026-01-01'}),
                              response({'markets':[{'ticker':'T', 'open_time':'2026-01-01T00:00:00Z', 'close_time':'2026-01-02T00:00:00Z'}], 'cursor':'more'}),
                              response({'trades':[{'trade_id':'one'}], 'cursor':'next'}), response({'candlesticks':[{'end_period_ts':1}]})]
    store=RawStore(tmp_path)
    result=kalshi.fetch_sample(store, market_limit=1, trade_pages=1, client=client)
    assert result['market_count']==1 and result['trade_count']==1
    assert not result['markets_complete'] and not result['markets'][0]['complete']
    records=list(store.iter_records('kalshi'))
    assert len(records)==4 and any(meta.get('next_cursor')=='next' for _,meta in records)


def test_bounds():
    with pytest.raises(ValueError): kalshi.fetch_sample(Mock(), market_limit=101)
