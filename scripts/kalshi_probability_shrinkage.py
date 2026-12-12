"""Exploratory fixed-time market-probability shrinkage; not a trading system."""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np

from pp.data.store import RawStore

SERIES = ('KXHIGHNY', 'KXCPI', 'KXBTCD')


def screen(records):
    markets, bars = {}, defaultdict(dict)
    for payload, meta in records:
        doc = json.loads(payload)
        if meta['url'].endswith('/historical/markets'):
            for m in doc.get('markets', []):
                markets[m['ticker']] = m
        elif '/candlesticks' in meta['url']:
            for bar in doc.get('candlesticks', []):
                bars[doc['ticker']][bar['end_period_ts']] = bar
    output = {}
    for series in SERIES:
        events = {}
        for ticker, m in sorted(markets.items()):
            if ticker.startswith(series+'-') and m.get('event_ticker') and ticker in bars:
                events.setdefault(m['event_ticker'], ticker)
        pairs = []
        for ticker in events.values():
            m = markets[ticker]
            if m.get('result') not in ('yes','no') or not m.get('settlement_ts'):
                continue
            try:
                open_ts = datetime.fromisoformat(m['open_time']).timestamp()
                settle_ts = datetime.fromisoformat(m['settlement_ts']).timestamp()
            except (ValueError, TypeError, KeyError):
                continue
            decision = open_ts + 86400
            if settle_ts <= decision:
                continue
            options = [(ts, bar) for ts, bar in bars[ticker].items()
                       if decision-7200 <= ts <= decision and (bar.get('price') or {}).get('close') is not None]
            if not options:
                continue
            _, bar = max(options, key=lambda item: item[0])
            try:
                probability = float(bar['price']['close'])
            except (ValueError, TypeError):
                continue
            if not 0 <= probability <= 1:
                continue
            pairs.append((probability,float(m['result']=='yes')))
        if not pairs:
            output[series] = {'events_available':len(events),'scored':0}
            continue
        p,y = np.array(pairs, dtype=float).T
        baseline = np.clip(p,1e-6,1-1e-6)
        shrink = np.clip(.9*p+.05,1e-6,1-1e-6)
        ll0 = -(y*np.log(baseline)+(1-y)*np.log1p(-baseline))
        ll1 = -(y*np.log(shrink)+(1-y)*np.log1p(-shrink))
        delta = ll1-ll0
        ci = None
        if len(delta) >= 10:
            draws = np.random.default_rng(20261129).choice(delta,(2000,len(delta))).mean(axis=1)
            ci = np.quantile(draws,[.025,.975]).tolist()
        output[series] = {'events_available':len(events),'scored':len(p),
                          'baseline_log_loss':float(ll0.mean()), 'shrink_log_loss':float(ll1.mean()),
                          'baseline_brier':float(np.mean((p-y)**2)), 'shrink_brier':float(np.mean((shrink-y)**2)),
                          'delta_log_loss':float(delta.mean()), 'event_bootstrap_ci_unadjusted':ci}
    return output


if __name__ == '__main__':
    result = {'scope':'adaptive exploratory; archived metadata unaudited; no holdout or execution claim',
              'results':screen(RawStore().iter_records('kalshi'))}
    out=Path('reports/kalshi/probability_shrinkage_exploratory.json')
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))
