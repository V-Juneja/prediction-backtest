"""Bounded, read-only Kalshi historical collector for authorized research.

Trade prints are not executable quotes. Settled metadata may be revised and
close_time may reflect actual settlement, so it cannot safely define a historical
prediction horizon without separately timestamped contract metadata.
"""
from datetime import datetime
from uuid import uuid4

from pp.data.http import PoliteClient

BASE = 'https://external-api.kalshi.com/trade-api/v2'


def _pages(store, endpoint, params, key, max_pages, client):
    rows = []
    cursor = None
    complete = False
    seen = set()
    for index in range(max_pages):
        query = dict(params)
        if cursor:
            query['cursor'] = cursor
        response = client.get(BASE + endpoint, params=query)
        doc = response.json()
        if not isinstance(doc, dict) or not isinstance(doc.get(key), list):
            raise TypeError(f'invalid {endpoint} response')
        store.write_raw('kalshi', f'{key}-{uuid4().hex}', response.content,
                        {'url': BASE + endpoint, 'params': query,
                         'next_cursor': doc.get('cursor') or None})
        rows.extend(doc[key])
        cursor = doc.get('cursor') or None
        if not cursor:
            complete = True
            break
        if cursor in seen:
            raise ValueError('Kalshi pagination cursor repeated')
        seen.add(cursor)
    return rows, complete


def fetch_sample(store, series='KXNBAGAME', market_limit=10, trade_pages=2, client=None, market_pages=1, candles_only=False):
    if not 1 <= market_limit <= 100 or not 1 <= trade_pages <= 10 or not 1 <= market_pages <= 10:
        raise ValueError('market_limit must be 1–100 and trade_pages 1–10')
    client = client or PoliteClient(min_interval=0.2)
    cutoff = client.get(BASE + '/historical/cutoff')
    store.write_raw('kalshi', f'cutoff-{uuid4().hex}', cutoff.content,
                    {'url': BASE + '/historical/cutoff', 'params': {}})
    markets, market_complete = _pages(store, '/historical/markets',
                                      {'series_ticker': series, 'limit': market_limit},
                                      'markets', market_pages, client)
    counts = []
    for market in markets:
        ticker = market.get('ticker')
        if not ticker:
            continue
        if candles_only:
            trades, complete = [], False
        else:
            trades, complete = _pages(store, '/historical/trades', {'ticker': ticker, 'limit': 1000},
                                      'trades', trade_pages, client)
        start = int(datetime.fromisoformat(market['open_time']).timestamp())
        end = int(datetime.fromisoformat(market['close_time']).timestamp())
        bars = []
        if end > start and end - start <= 5000 * 3600:
            endpoint = f'/historical/markets/{ticker}/candlesticks'
            query = {'start_ts': start, 'end_ts': end, 'period_interval': 60}
            response = client.get(BASE + endpoint, params=query)
            document = response.json()
            bars = document.get('candlesticks', [])
            if not isinstance(bars, list):
                raise TypeError('invalid candlestick response')
            store.write_raw('kalshi', f'candlesticks-{uuid4().hex}', response.content,
                            {'url': BASE + endpoint, 'params': query})
        counts.append({'ticker': ticker, 'trade_count': len(trades), 'complete': complete,
                       'hourly_candles': len(bars)})
    return {'series': series, 'market_count': len(markets), 'markets_complete': market_complete,
            'trade_count': sum(x['trade_count'] for x in counts),
            'hourly_candles': sum(x['hourly_candles'] for x in counts), 'markets': counts,
            'note': 'Bounded sample; trade prints are not executable quotes. Ex-post close times are not safe prediction horizons.'}
