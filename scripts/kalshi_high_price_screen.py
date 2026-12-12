"""Exploratory one-entry-per-contract high-price screen; candles are not fills."""
import json, math, csv
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from pp.data.store import RawStore
markets={}; bars=defaultdict(dict)
for payload,meta in RawStore().iter_records('kalshi'):
    doc=json.loads(payload)
    if meta['url'].endswith('/historical/markets'):
        for m in doc.get('markets',[]): markets[m['ticker']]=m
    elif '/candlesticks' in meta['url']:
        for b in doc.get('candlesticks',[]): bars[doc['ticker']][b['end_period_ts']]=b
out=Path('reports/kalshi/high_price_screen');out.mkdir(parents=True,exist_ok=True)
rows=[]
for threshold in (.90,.95,.98,.99):
 for side in ('yes','no'):
  for ticker,m in markets.items():
   if m.get('result') not in ('yes','no'):continue
   try: cutoff=min(datetime.fromisoformat(m[k]).timestamp() for k in ('close_time','settlement_ts') if m.get(k))
   except (ValueError,TypeError):continue
   for ts,b in sorted(bars[ticker].items()):
    if ts>=cutoff:continue
    try:
     bid=float(b['yes_bid']['close']); ask=float(b['yes_ask']['close'])
     if not 0<=bid<=ask<=1:continue
     price=ask if side=='yes' else 1-bid
     if not threshold<=price<1:continue
     win=int(m['result']==side)
     # Generic taker-fee sensitivity, not audited historical series fee.
     fee=math.ceil(.07*100*price*(1-price)*100)/100/100
     rows.append(dict(threshold=threshold,side=side,ticker=ticker,event=m.get('event_ticker'),ts=ts,price=price,win=win,fee=fee,net=win-price-fee))
     break
    except (KeyError,ValueError,TypeError):continue
summary=[]
for t in (.90,.95,.98,.99):
 for side in ('yes','no'):
  r=[x for x in rows if x['threshold']==t and x['side']==side]
  if r:
   cost=sum(x['price']+x['fee'] for x in r); pnl=sum(x['net'] for x in r)
   summary.append(dict(threshold=t,side=side,n=len(r),events=len(set(x['event'] for x in r)),wins=sum(x['win'] for x in r),win_rate=sum(x['win'] for x in r)/len(r),cost=cost,net=pnl,roi=pnl/cost))
(out/'summary.json').write_text(json.dumps({'scope':'Exploratory archived sample; candle close quotes are hypothetical fills; generic 100-contract taker fee; no capacity claim; no holdout used','markets':len(markets),'markets_with_candles':len(bars),'results':summary},indent=2))
if rows:
 with (out/'trades.csv').open('w') as f:
  w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
print((out/'summary.json').read_text())
