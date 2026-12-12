"""Read-only sequential CPI order-book diagnostic; does not place trades."""
from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import UTC, datetime
from itertools import combinations
from pathlib import Path
from uuid import uuid4

from pp.data.http import PoliteClient
from pp.data.store import RawStore
from scripts.kalshi_weather_live_snapshot import top

BASE='https://external-api.kalshi.com/trade-api/v2'


def capture():
    client=PoliteClient(min_interval=.2);store=RawStore()
    url=BASE+'/markets';params={'series_ticker':'KXCPI','status':'open','limit':100}
    start=datetime.now(UTC).isoformat();response=client.get(url,params=params);received=datetime.now(UTC).isoformat()
    store.write_raw('kalshi_live',f'cpi-markets-{uuid4().hex}',response.content,
                    {'url':url,'params':params,'request_started_at':start,'response_received_at':received})
    data=response.json();groups=defaultdict(list)
    for m in data.get('markets',[]):
        match=re.search(r'increases by more than\s+(-?\d+(?:\.\d+)?)%',m.get('rules_primary',''),re.IGNORECASE)
        if match and m.get('event_ticker') and m.get('ticker'):
            groups[m['event_ticker']].append((float(match.group(1)),m['ticker']))
    if not groups:return {'events_returned':0,'error':'No open CPI threshold markets returned'}
    event=min(groups,key=lambda k:(-len(groups[k]),k))
    legs=[];missing=[]
    for threshold,ticker in sorted(groups[event]):
        endpoint=BASE+'/markets/'+ticker+'/orderbook';start=datetime.now(UTC).isoformat()
        response=client.get(endpoint);received=datetime.now(UTC).isoformat()
        store.write_raw('kalshi_live',f'cpi-book-{uuid4().hex}',response.content,
                        {'url':endpoint,'params':{},'request_started_at':start,'response_received_at':received,'event':event})
        book=response.json().get('orderbook_fp',{});yes=top(book.get('yes_dollars'));no=top(book.get('no_dollars'))
        if yes is None or no is None:
            missing.append(ticker);continue
        legs.append({'threshold':threshold,'ticker':ticker,'yes_bid':yes[0],'yes_ask':round(1-no[0],6),
                     'bid_size':yes[1],'ask_size':no[1],'start':start,'received':received})
    crossings=[]
    for low,high in combinations(legs,2):
        if low['threshold']<high['threshold'] and high['yes_bid']>low['yes_ask']:
            crossings.append({'low':low['ticker'],'high':high['ticker'],'gap':round(high['yes_bid']-low['yes_ask'],6),
                              'minimum_best_size':min(low['ask_size'],high['bid_size'])})
    return {'event':event,'page_has_more':bool(data.get('cursor')),'contracts':len(groups[event]),
            'legs_with_both_sides':len(legs),'missing':missing,'crossings':crossings,'legs':legs,
            'caveat':'Sequential snapshots, not simultaneous executable fills; no fees, market impact, or trading claim.'}


if __name__=='__main__':
    result=capture();p=Path('reports/kalshi/cpi_live_snapshot.json');p.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
