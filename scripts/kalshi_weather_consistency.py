"""Diagnostic of temperature-bucket quote sums; never an order signal."""
from __future__ import annotations

import json
import re
from collections import defaultdict
from itertools import pairwise
from pathlib import Path

from pp.data.store import RawStore


def bounds(text):
    less=re.search(r'less than\s+(-?\d+)',text,re.IGNORECASE)
    greater=re.search(r'greater than\s+(-?\d+)',text,re.IGNORECASE)
    between=re.search(r'between\s+(-?\d+)\s*[-–]\s*(-?\d+)',text,re.IGNORECASE)
    if less: return (None,int(less.group(1))-1)
    if greater: return (int(greater.group(1))+1,None)
    if between: return (int(between.group(1)),int(between.group(2)))
    return None


def complete(ranges):
    if len(ranges)<3 or any(r is None for r in ranges): return False
    ordered=sorted(ranges,key=lambda r:float('-inf') if r[0] is None else r[0])
    if ordered[0][0] is not None or ordered[-1][1] is not None: return False
    for left,right in pairwise(ordered):
        if left[1] is None or right[0] is None or left[1]+1 != right[0]: return False
    return all(lo is None or hi is None or lo<=hi for lo,hi in ordered)


def screen(records):
    markets,bars={},defaultdict(dict)
    for payload,meta in records:
        doc=json.loads(payload)
        if meta['url'].endswith('/historical/markets'):
            for m in doc.get('markets',[]):
                if m.get('ticker','').startswith('KXHIGHNY-'):
                    markets[m['ticker']]=m
        elif '/candlesticks' in meta['url'] and doc.get('ticker','').startswith('KXHIGHNY-'):
            for bar in doc.get('candlesticks',[]):bars[doc['ticker']][bar['end_period_ts']]=bar
    events=defaultdict(list)
    for ticker,m in markets.items():
        if m.get('event_ticker'):events[m['event_ticker']].append(ticker)
    event_count=checks=buy_gaps=sell_gaps=0
    min_asks=max_bids=None
    gap_events=set()
    candidates=[]
    for event,tickers in sorted(events.items()):
        if not complete([bounds(markets[t].get('rules_primary','')) for t in tickers]):continue
        if any(not bars[t] for t in tickers):continue
        common=set.intersection(*(set(bars[t]) for t in tickers))
        event_checks=0
        for ts in common:
            quotes=[]
            for ticker in tickers:
                b=bars[ticker][ts]
                try:bid=float(b['yes_bid']['close']);ask=float(b['yes_ask']['close']);volume=float(b.get('volume') or 0)
                except (KeyError,TypeError,ValueError):break
                if not (0 < bid <= ask < 1 and volume>0):break
                quotes.append((bid,ask))
            if len(quotes)!=len(tickers):continue
            asks=sum(x[1] for x in quotes);bids=sum(x[0] for x in quotes)
            checks+=1;event_checks+=1;buy_gaps+=int(asks<1);sell_gaps+=int(bids>1)
            if asks<1 or bids>1:
                gap_events.add(event)
                candidates.append({'event':event, 'hour_end_unix':ts, 'sum_asks':round(asks,6), 'sum_bids':round(bids,6), 'buckets':len(tickers)})
            min_asks=asks if min_asks is None else min(min_asks,asks)
            max_bids=bids if max_bids is None else max(max_bids,bids)
        event_count+=int(event_checks>0)
    return {'complete_events_with_quotes':event_count,'hourly_checks':checks,'sum_ask_below_one':buy_gaps,
            'sum_bid_above_one':sell_gaps,'gap_events':len(gap_events),
            'examples':sorted(candidates,key=lambda x:(x['sum_asks'],x['event'],x['hour_end_unix']))[:10],
            'minimum_sum_asks':min_asks,'maximum_sum_bids':max_bids,
            'caveat':'Hourly quotes may be asynchronous and stale; no depth, fees, latency, actual fills, or live edge verified.'}


if __name__=='__main__':
    result=screen(RawStore().iter_records('kalshi'))
    p=Path('reports/kalshi/weather_consistency_exploratory.json');p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
