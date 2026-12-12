"""Examine selected CPI threshold anomalies using minute bars, without trading."""
from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

from pp.data.http import PoliteClient
from pp.data.store import RawStore

BASE='https://external-api.kalshi.com/trade-api/v2'


def audit():
    store=RawStore();client=PoliteClient(min_interval=.2)
    examples=json.loads(Path('reports/kalshi/cpi_threshold_exploratory.json').read_text())['examples']
    results=[]
    for example in examples:
        series=[];end=example['hour_end']
        for ticker in (example['low_ticker'],example['high_ticker']):
            url=BASE+f'/historical/markets/{ticker}/candlesticks'
            params={'start_ts':end-3600,'end_ts':end,'period_interval':1}
            response=client.get(url,params=params);data=response.json()
            store.write_raw('kalshi_minute',f'cpi-{uuid4().hex}',response.content,{'url':url,'params':params,'event':example['event']})
            series.append({x['end_period_ts']:x for x in data['candlesticks']})
        matches=crossings=0
        for ts in sorted(set(series[0]) & set(series[1])):
            try:
                lo,hi=series[0][ts],series[1][ts]
                lb=float(lo['yes_bid']['close']);la=float(lo['yes_ask']['close'])
                hb=float(hi['yes_bid']['close']);ha=float(hi['yes_ask']['close'])
                lv=float(lo.get('volume') or 0);hv=float(hi.get('volume') or 0)
            except (KeyError,ValueError,TypeError):continue
            if not (0<lb<=la<1 and 0<hb<=ha<1 and lv>0 and hv>0):continue
            matches+=1;crossings+=int(hb>la)
        results.append({'event':example['event'],'hour_end':end,'matched_minutes':matches,'apparent_crossings':crossings})
    return {'selected_pair_hours':len(results),'matched_minutes':sum(x['matched_minutes'] for x in results),
            'pair_hours_with_crossings':sum(bool(x['apparent_crossings']) for x in results),'rows':results,
            'caveat':'Adaptive selected sample; minute closes can be asynchronous; no depth, fees, fills or verified edge.'}


if __name__=='__main__':
    r=audit();p=Path('reports/kalshi/cpi_minute_audit.json');p.write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r,indent=2))
