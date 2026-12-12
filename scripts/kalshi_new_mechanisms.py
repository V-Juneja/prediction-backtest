"""Exploratory preregistered volume and anchoring checks on Kalshi candles."""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import numpy as np

from pp.data.store import RawStore

SERIES = ('KXHIGHNY', 'KXCPI', 'KXBTC', 'KXBTCD')


def screen(records):
    markets, bars = {}, defaultdict(dict)
    for payload, meta in records:
        doc = json.loads(payload)
        if meta['url'].endswith('/historical/markets'):
            for m in doc.get('markets', []):
                markets[m['ticker']] = m.get('event_ticker')
        elif '/candlesticks' in meta['url']:
            for bar in doc.get('candlesticks', []):
                bars[doc['ticker']][bar['end_period_ts']] = bar
    output = {}
    for series in SERIES:
        events = {}
        for ticker, event in sorted(markets.items()):
            if ticker.startswith(series+'-') and event and ticker in bars:
                events.setdefault(event, ticker)
        results = {'volume_shock': defaultdict(list), 'round_anchor': defaultdict(list)}
        for event, ticker in events.items():
            rows = []
            for ts, bar in sorted(bars[ticker].items()):
                try:
                    bid, ask = float(bar['yes_bid']['close']), float(bar['yes_ask']['close'])
                    volume = float(bar.get('volume') or 0)
                except (TypeError, ValueError, KeyError):
                    continue
                if 0 < bid <= ask < 1 and volume > 0:
                    rows.append((ts,bid,ask,volume))
            for i in range(1, len(rows)-1):
                if rows[i][0]-rows[i-1][0] != 3600 or rows[i+1][0]-rows[i][0] != 3600:
                    continue
                prev, cur, nxt = rows[i-1], rows[i], rows[i+1]
                mid, prev_mid = (cur[1]+cur[2])/2, (prev[1]+prev[2])/2
                up, down = nxt[1]-cur[2], cur[1]-nxt[2]
                window = rows[i-12:i+1] if i >= 12 else []
                if window and all(window[k+1][0]-window[k][0] == 3600 for k in range(len(window)-1)):
                    typical = np.mean([x[3] for x in rows[i-12:i]])
                    if cur[3] > 2*typical and mid != prev_mid:
                        results['volume_shock'][event].append(up if mid > prev_mid else down)
                if 0 < abs(mid-.5) <= .03:
                    results['round_anchor'][event].append(up if mid < .5 else down)
        output[series] = {'events_available':len(events), 'strategies':{}}
        for name, by_event in results.items():
            means = np.array([np.mean(x) for x in by_event.values()])
            ci = None
            if len(means) >= 10:
                draws = np.random.default_rng(20261129).choice(means, (2000,len(means))).mean(axis=1)
                ci = np.quantile(draws,[.025,.975]).tolist()
            output[series]['strategies'][name] = {'events':len(means),
                'signals':sum(map(len,by_event.values())),
                'mean_event_return_before_fees':float(means.mean()) if len(means) else None,
                'event_bootstrap_ci_unadjusted':ci}
    return output


if __name__ == '__main__':
    result = {'scope':'adaptive exploratory; optimistic execution; no fees; no holdout',
              'results':screen(RawStore().iter_records('kalshi'))}
    out = Path('reports/kalshi/new_mechanisms_exploratory.json')
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result, indent=2))
