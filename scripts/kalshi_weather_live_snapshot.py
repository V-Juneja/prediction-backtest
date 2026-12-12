"""One-shot read-only sequential weather order-book diagnostic; never trades."""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from pp.data.http import PoliteClient
from pp.data.store import RawStore
from scripts.kalshi_weather_consistency import bounds, complete

BASE='https://external-api.kalshi.com/trade-api/v2'


def top(levels):
    good=[]
    for level in levels or []:
        try:
            p,size=map(float,level)
            if 0 < p < 1 and size > 0:good.append((p,size))
        except (ValueError,TypeError):
            continue
    return max(good,default=None)


def capture():
    client=PoliteClient(min_interval=.2);store=RawStore()
    url=BASE+'/markets';params={'series_ticker':'KXHIGHNY','status':'open','limit':100}
    start=datetime.now(UTC).isoformat();res=client.get(url,params=params);received=datetime.now(UTC).isoformat()
    store.write_raw('kalshi_live',f'markets-{uuid4().hex}',res.content,{'url':url,'params':params,'request_started_at':start,'response_received_at':received})
    data=res.json();groups=defaultdict(dict)
    for m in data.get('markets',[]):
        if m.get('event_ticker') and m.get('ticker'):groups[m['event_ticker']][m['ticker']]=m
    results=[]
    incomplete=[]
    for event,markets in sorted(groups.items()):
        if not complete([bounds(m.get('rules_primary','')) for m in markets.values()]):continue
        legs=[]
        missing=[]
        for ticker in sorted(markets):
            endpoint=BASE+'/markets/'+ticker+'/orderbook';start=datetime.now(UTC).isoformat()
            response=client.get(endpoint);received=datetime.now(UTC).isoformat();body=response.json()
            store.write_raw('kalshi_live',f'book-{uuid4().hex}',response.content,
                {'url':endpoint,'params':{},'request_started_at':start,'response_received_at':received,'event':event})
            book=body.get('orderbook_fp',{});yes=top(book.get('yes_dollars'));no=top(book.get('no_dollars'))
            if yes is None or no is None:
                missing.append({'ticker':ticker,'has_yes_bid':yes is not None,'has_no_bid':no is not None})
                continue
            legs.append({'ticker':ticker,'yes_bid':yes[0],'yes_ask':round(1-no[0],6),
                         'bid_size':yes[1],'ask_size':no[1],'start':start,'received':received})
        if len(legs)==len(markets):
            results.append({'event':event,'sum_asks':sum(x['yes_ask'] for x in legs),
                            'sum_bids':sum(x['yes_bid'] for x in legs),
                            'min_ask_size':min(x['ask_size'] for x in legs),
                            'min_bid_size':min(x['bid_size'] for x in legs),'legs':legs})
        else:
            incomplete.append({'event':event,'missing':missing,'legs_with_both_sides':len(legs)})
    return {'incomplete_events':incomplete,'page_has_more':bool(data.get('cursor')),'complete_events_sampled':len(results),'events':results,
            'caveat':'Sequential snapshots, not simultaneous or executable; no fees, fill or arbitrage claim.'}


if __name__=='__main__':
    report=capture();p=Path('reports/kalshi/weather_live_snapshot.json');p.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))
