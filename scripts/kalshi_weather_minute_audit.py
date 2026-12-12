"""Examine selected hourly quote-sum anomalies with minute candles."""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from uuid import uuid4

from pp.data.http import PoliteClient
from pp.data.store import RawStore
from scripts.kalshi_weather_consistency import bounds, complete

BASE = 'https://external-api.kalshi.com/trade-api/v2'


def audit():
    store=RawStore(); client=PoliteClient(min_interval=.2)
    candidates=json.loads(Path('reports/kalshi/weather_consistency_exploratory.json').read_text())['examples']
    markets=defaultdict(dict)
    for payload,meta in store.iter_records('kalshi'):
        if meta['url'].endswith('/historical/markets'):
            for m in json.loads(payload).get('markets',[]):
                if m.get('event_ticker'):markets[m['event_ticker']][m['ticker']]=m
    rows=[]
    for candidate in candidates:
        event=candidate['event'];end=candidate['hour_end_unix'];bucket=markets[event]
        if not complete([bounds(x.get('rules_primary','')) for x in bucket.values()]):
            continue
        quotes=[]
        for ticker in sorted(bucket):
            endpoint=f'/historical/markets/{ticker}/candlesticks'
            params={'start_ts':end-3600,'end_ts':end,'period_interval':1}
            response=client.get(BASE+endpoint,params=params)
            doc=response.json()
            if not isinstance(doc.get('candlesticks'),list):raise TypeError('Invalid candle response')
            store.write_raw('kalshi_minute',f'candles-{uuid4().hex}',response.content,
                            {'url':BASE+endpoint,'params':params,'event':event})
            quotes.append({bar['end_period_ts']:bar for bar in doc['candlesticks']})
        matched=set.intersection(*(set(x) for x in quotes)) if quotes else set()
        checks=buy=sell=0
        for ts in sorted(matched):
            values=[]
            for series in quotes:
                bar=series[ts]
                try:
                    bid=float(bar['yes_bid']['close']);ask=float(bar['yes_ask']['close']);volume=float(bar.get('volume') or 0)
                except (ValueError,TypeError,KeyError):break
                if not (0 < bid <= ask < 1 and volume>0):break
                values.append((bid,ask))
            if len(values)!=len(quotes):continue
            checks+=1;buy+=int(sum(x[1] for x in values)<1);sell+=int(sum(x[0] for x in values)>1)
        rows.append({'event':event,'hour_end_unix':end,'matched_minutes':checks,'ask_below_one':buy,'bid_above_one':sell})
    return {'selected_event_hours':len(rows),'matched_minutes':sum(x['matched_minutes'] for x in rows),
            'event_hours_with_any_gap':sum(bool(x['ask_below_one'] or x['bid_above_one']) for x in rows),
            'rows':rows,'caveat':'Adaptive selection, minute bars are not synchronized executable quotes; no fees, depth, fills or edge claim.'}


if __name__=='__main__':
    result=audit();p=Path('reports/kalshi/weather_minute_audit.json');p.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
