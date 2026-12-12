"""Descriptive one-hour momentum screen of locally collected Kalshi candles.

Uses one market per event; signal at an hourly bar close, hypothetical entry
at that same close and exit at the next. This zero-latency, no-fee screen is
optimistic and exploratory; historical candles do not guarantee any fill.
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from pp.data.store import RawStore


def screen(records):
    markets, candles = {}, defaultdict(dict)
    for payload, meta in records:
        doc = json.loads(payload)
        if meta['url'].endswith('/historical/markets'):
            for market in doc.get('markets', []):
                markets[market['ticker']] = market.get('event_ticker')
        elif '/candlesticks' in meta['url']:
            ticker = doc['ticker']
            for bar in doc.get('candlesticks', []):
                candles[ticker][bar['end_period_ts']] = bar
    representatives = {}
    for ticker, event in sorted(markets.items()):
        if event and ticker in candles:
            representatives.setdefault(event, ticker)
    returns = []
    counts = defaultdict(int)
    for event, ticker in representatives.items():
        series = sorted(candles[ticker].items())
        valid = []
        for ts, bar in series:
            try:
                bid, ask = float(bar['yes_bid']['close']), float(bar['yes_ask']['close'])
            except (TypeError, ValueError, KeyError):
                continue
            if 0 < bid <= ask < 1 and float(bar.get('volume') or 0) > 0:
                valid.append((ts, bid, ask))
        for previous, current, nxt in zip(valid, valid[1:], valid[2:], strict=False):
            if current[0]-previous[0] != 3600 or nxt[0]-current[0] != 3600:
                continue
            prev_mid = (previous[1]+previous[2])/2
            mid = (current[1]+current[2])/2
            if mid > prev_mid:
                pnl = nxt[1] - current[2]
            elif mid < prev_mid:
                pnl = current[1] - nxt[2]
            else:
                continue
            returns.append(pnl); counts[event] += 1
    return {'markets':len(representatives), 'events_with_signals':len(counts), 'signals':len(returns),
            'mean_per_contract_before_fees':sum(returns)/len(returns) if returns else None,
            'positive_fraction_before_fees':sum(x>0 for x in returns)/len(returns) if returns else None,
            'caveat':'Exploratory, overlapping signals, zero latency, no fees or fill guarantees; no edge or significance claim.'}


if __name__ == '__main__':
    result = screen(RawStore().iter_records('kalshi'))
    path = Path('reports/kalshi/exploratory_momentum.json')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result, indent=2))
