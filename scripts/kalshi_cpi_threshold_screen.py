"""Explore nested CPI contract quote consistency; no execution is implied."""
from __future__ import annotations

import json
import re
from collections import defaultdict
from itertools import combinations
from pathlib import Path

from pp.data.store import RawStore


def screen(records):
    markets,bars={},defaultdict(dict)
    for payload,meta in records:
        doc=json.loads(payload)
        if meta['url'].endswith('/historical/markets'):
            for m in doc.get('markets',[]):
                if m.get('ticker','').startswith('KXCPI-'):markets[m['ticker']]=m
        elif '/candlesticks' in meta['url'] and doc.get('ticker','').startswith('KXCPI-'):
            for bar in doc.get('candlesticks',[]):bars[doc['ticker']][bar['end_period_ts']]=bar
    groups=defaultdict(list)
    for ticker,m in markets.items():
        match=re.search(r'increases by more than\s+(-?\d+(?:\.\d+)?)%',m.get('rules_primary',''),re.IGNORECASE)
        if match and m.get('event_ticker') and bars[ticker]:groups[m['event_ticker']].append((float(match.group(1)),ticker))
    checks=0;crossings=[];events_checked=set()
    for event,contracts in sorted(groups.items()):
        for (low,lt),(high,ht) in combinations(sorted(contracts),2):
            if low>=high:continue
            for ts in sorted(set(bars[lt]) & set(bars[ht])):
                try:
                    a=bars[lt][ts];b=bars[ht][ts]
                    la=float(a['yes_ask']['close']);lb=float(a['yes_bid']['close'])
                    ha=float(b['yes_ask']['close']);hb=float(b['yes_bid']['close'])
                    av=float(a.get('volume') or 0);bv=float(b.get('volume') or 0)
                except (KeyError,TypeError,ValueError):continue
                if not (0<lb<=la<1 and 0<hb<=ha<1 and av>0 and bv>0):continue
                checks+=1;events_checked.add(event)
                if hb>la:crossings.append({'event':event,'hour_end':ts,'low_ticker':lt,'high_ticker':ht,'apparent_gap':round(hb-la,6)})
    return {'events_checked':len(events_checked),'pair_hour_checks':checks,'crossed_checks':len(crossings),
            'events_with_crossing':len({x['event'] for x in crossings}),
            'examples':sorted(crossings,key=lambda x:-x['apparent_gap'])[:10],
            'caveat':'Hourly quotes may be asynchronous; no fees, depth, execution, or verified edge.'}


if __name__=='__main__':
    result=screen(RawStore().iter_records('kalshi'))
    p=Path('reports/kalshi/cpi_threshold_exploratory.json');p.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))
