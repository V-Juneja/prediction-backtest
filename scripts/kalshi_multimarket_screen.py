"""Preregistered descriptive screening; never a live-trading signal."""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import numpy as np

from pp.data.store import RawStore

SERIES = ('KXHIGHNY', 'KXCPI', 'KXBTC', 'KXBTCD')


def screen(records):
    markets, candles = {}, defaultdict(dict)
    for payload, meta in records:
        doc = json.loads(payload)
        if meta['url'].endswith('/historical/markets'):
            for m in doc.get('markets', []):
                markets[m['ticker']] = m.get('event_ticker')
        elif '/candlesticks' in meta['url']:
            for bar in doc.get('candlesticks', []):
                candles[doc['ticker']][bar['end_period_ts']] = bar
    output = {}
    for series in SERIES:
        events = {}
        for ticker, event in sorted(markets.items()):
            if ticker.startswith(series + '-') and event and ticker in candles:
                events.setdefault(event, ticker)
        values = {'momentum': defaultdict(list), 'reversal': defaultdict(list)}
        for event, ticker in events.items():
            rows = []
            for ts, bar in sorted(candles[ticker].items()):
                try:
                    bid, ask = float(bar['yes_bid']['close']), float(bar['yes_ask']['close'])
                    volume = float(bar.get('volume') or 0)
                except (TypeError, ValueError, KeyError):
                    continue
                if 0 < bid <= ask < 1 and volume > 0:
                    rows.append((ts, bid, ask))
            for prev, cur, nxt in zip(rows, rows[1:], rows[2:], strict=False):
                if cur[0]-prev[0] != 3600 or nxt[0]-cur[0] != 3600:
                    continue
                change = (cur[1]+cur[2]) - (prev[1]+prev[2])
                if change == 0:
                    continue
                long_pnl, short_pnl = nxt[1] - cur[2], cur[1] - nxt[2]
                values['momentum'][event].append(long_pnl if change > 0 else short_pnl)
                values['reversal'][event].append(short_pnl if change > 0 else long_pnl)
        output[series] = {'events_available':len(events), 'strategies':{}}
        for strategy, by_event in values.items():
            event_means = np.array([np.mean(x) for x in by_event.values()], dtype=float)
            ci = None
            if len(event_means) >= 10:
                rng = np.random.default_rng(20261129)
                draws = rng.choice(event_means, size=(2000,len(event_means)), replace=True).mean(axis=1)
                ci = np.quantile(draws, [.025,.975]).tolist()
            output[series]['strategies'][strategy] = {
                'events':len(event_means), 'signals':sum(map(len,by_event.values())),
                'mean_event_return_before_fees':float(event_means.mean()) if len(event_means) else None,
                'event_bootstrap_ci_unadjusted':ci}
    return output


if __name__ == '__main__':
    result = {'scope':'exploratory, optimistic execution, no fees, no holdout',
              'results':screen(RawStore().iter_records('kalshi'))}
    out = Path('reports/kalshi/multimarket_exploratory.json')
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result, indent=2))
