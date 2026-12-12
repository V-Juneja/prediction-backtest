"""Auditable exploratory strategy screens on archived candles; not fill replay."""
import csv,json,math
from datetime import datetime
from collections import defaultdict
from pathlib import Path
import numpy as np
from pp.data.store import RawStore
names='YES NO basket|Complete outcome basket|NO outcome basket|Nested thresholds|Nested deadlines|Range replication|Adjacent ranges|Subset superset|Cross venue|Duplicate contracts|Winner qualification|Majority control|At least one|Exclusive pair|Constraint solver|Patient limits|Spread improvement|Depth sizing|Time slicing|Market making|Inventory skew|News pause|Stale quotes|Spread reversion|Liquidity rewards|Temperature ensemble|Station bias|High nowcast|Low nowcast|Temperature brackets|Weather rounding|Rain occurrence|Rain amount|Snow amount|Wind threshold|Forecast update lag|Model disagreement|Climatology|Weather regimes|Observation settlement gap|CPI components|CPI rounding|Payroll consensus|Unemployment|GDP vintage|PPI model|Retail sales|Claims calendar|Inflation base effects|Fed distribution|Fed path|Release propagation|Consensus dispersion|Holiday book|Revision model|No vig sports|Sports consensus|Lineup update|Injury update|Pitcher|Goalie|Rest travel|Sports weather|Tournament|Championship progression|Live sports|Player minutes|Overtime mismatch|Series model|Sports public bias|Poll aggregation|Fundamentals polls|State national|Senate simulation|Delegates|Turnout|Official results|Race call rules|Incumbency bias|Coalitions|Earnings threshold|Revenue earnings|Product launch|Regulatory deadline|Merger|Filing trigger|Announcement source|Hazard model|Launch delay|Conditional features|Calibration correction|Longshot bias|Favorite bias|Expiry calibration|News drift|Overreaction|Lead lag|Fractional Kelly|Correlation cap|Strategy ensemble'.split('|')
assert len(names)==100
markets={};bars=defaultdict(dict)
for payload,meta in RawStore().iter_records('kalshi'):
 d=json.loads(payload)
 if meta['url'].endswith('/historical/markets'):
  for m in d.get('markets',[]):markets[m['ticker']]=m
 elif '/candlesticks' in meta['url']:
  for b in d.get('candlesticks',[]):bars[d['ticker']][b['end_period_ts']]=b
out=Path('reports/kalshi/tournament');out.mkdir(parents=True,exist_ok=True)
inventory=[]
for i,name in enumerate(names,1):
 reason='Requires timestamped external features or verified contract relations absent from this screen'
 if i in range(16,26):reason='Requires historical depth, queue, latency or reward data'
 if i in (98,99,100):reason='Portfolio overlay: requires independently validated base strategy; not standalone edge'
 if i in (92,93):reason='Exploratory price-band settlement screen implemented; no execution or significance claim'
 inventory.append({'id':i,'name':name,'status':'screened' if i in (92,93) else 'not_tested','reason':reason})
trades=[]
for ticker,m in markets.items():
 if m.get('result') not in ('yes','no'):continue
 try: settled=datetime.fromisoformat(m['settlement_ts']).timestamp()
 except (KeyError,ValueError,TypeError):continue
 valid=[]
 for ts,b in sorted(bars[ticker].items()):
  try:
   if ts>=settled:continue
   bid=float(b['yes_bid']['close']);ask=float(b['yes_ask']['close']);v=float(b.get('volume') or 0)
   if 0<bid<=ask<1 and ask-bid<=.05 and v>0:valid.append((ts,bid,ask))
  except (KeyError,TypeError,ValueError):continue
 for band,lo,hi in [('longshot',.01,.10),('favorite',.90,.95),('favorite95',.95,.98),('favorite98',.98,.991)]:
  for side in ('yes','no'):
   for ts,bid,ask in valid:
    price=ask if side=='yes' else 1-bid
    if lo<=price<hi:
     fee=math.ceil(.07*100*price*(1-price)*100)/100/100
     trades.append({'strategy':band+'_'+side,'ticker':ticker,'event':m.get('event_ticker') or ticker,'series':ticker.split('-')[0],'ts':ts,'price':price,'fee':fee,'net':int(m['result']==side)-price-fee})
     break
summary=[]
for strategy in sorted(set(x['strategy'] for x in trades)):
 for series in sorted(set(x['series'] for x in trades)):
  r=[x for x in trades if x['strategy']==strategy and x['series']==series]
  events=sorted(set(x['event'] for x in r),key=lambda e:min(x['ts'] for x in r if x['event']==e));cut=int(len(events)*.7)
  for split,ids in [('development',set(events[:cut])),('later_evaluation',set(events[cut:]))]:
   rr=[x for x in r if x['event'] in ids]
   if not rr:continue
   grouped=defaultdict(list)
   for x in rr:grouped[x['event']].append(x['net'])
   means=np.array([np.mean(v) for v in grouped.values()]);ci=None
   if len(means)>=10:
    draws=np.random.default_rng(42).choice(means,(2000,len(means))).mean(1);ci=np.quantile(draws,[.025,.975]).tolist()
   cost=sum(x['price']+x['fee'] for x in rr)
   summary.append({'strategy':strategy,'series':series,'split':split,'trades':len(rr),'events':len(ids),'net':sum(x['net'] for x in rr),'roi':sum(x['net'] for x in rr)/cost,'event_mean_pnl_ci_unadjusted':ci})
for name,rows in [('inventory',inventory),('trades',trades),('summary',summary)]:
 (out/(name+'.json')).write_text(json.dumps(rows,indent=2))
 if rows:
  with (out/(name+'.csv')).open('w') as f:
   w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
ranked=sorted([r for r in summary if r['split']=='later_evaluation' and r['events']>=10],key=lambda r:r['roi'],reverse=True)
(out/'ranking.json').write_text(json.dumps({'scope':'Exploratory reused sample, no untouched holdout; fee sensitivity only, no fill guarantee; variants are not independent strategies; do not infer 100 tests','ranked_measured_variants':ranked,'validated_profitable_strategies':[]},indent=2))
print(json.dumps({'inventory':len(inventory),'screened_original_ideas':2,'trade_rows':len(trades),'top_measured_variants':ranked[:10]},indent=2))
