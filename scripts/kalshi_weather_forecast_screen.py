"""Adaptive point-in-time weather forecast diagnostic, not a trade signal."""
from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
from scipy.special import logit
from sklearn.linear_model import LogisticRegression

from pp.data.store import RawStore


def construct(kalshi_records, forecasts, direction='above'):
    if direction not in ('above','below'):
        raise ValueError('direction must be above or below')
    markets, bars = {}, defaultdict(dict)
    for payload,meta in kalshi_records:
        doc=json.loads(payload)
        if meta['url'].endswith('/historical/markets'):
            for m in doc.get('markets',[]):
                if m['ticker'].startswith('KXHIGHNY-'):
                    markets[m['ticker']]=m
        elif '/candlesticks' in meta['url'] and doc.get('ticker','').startswith('KXHIGHNY-'):
            for b in doc.get('candlesticks',[]):
                bars[doc['ticker']][b['end_period_ts']]=b
    events=defaultdict(list)
    for ticker,m in markets.items():
        if m.get('event_ticker') and ticker in bars:
            events[m['event_ticker']].append(ticker)
    ny=ZoneInfo('America/New_York')
    output=[]
    for event,tickers in sorted(events.items()):
        try:
            target=datetime.strptime(event.split('-')[1],'%y%b%d').date()
            runtime=datetime.combine(target-timedelta(days=1),datetime.min.time(),tzinfo=UTC)+timedelta(hours=12)
            decision=runtime+timedelta(hours=6)
            forecasts_on_day=forecasts.get(target.isoformat(),[])
            vals=[]
            for f in forecasts_on_day:
                run=datetime.fromisoformat(f['runtime_utc']).replace(tzinfo=UTC)
                valid=datetime.fromisoformat(f['ftime_utc']).replace(tzinfo=UTC)
                if run==runtime and valid.astimezone(ny).date()==target and f.get('tmp') is not None:
                    vals.append(float(f['tmp']))
            if not vals:
                continue
            forecast=max(vals)
        except (ValueError,KeyError,IndexError,TypeError):
            continue
        candidates=[]
        for ticker in sorted(tickers):
            m=markets[ticker]
            phrase = 'greater than' if direction == 'above' else 'less than'
            threshold=re.search(phrase + r'\s+(-?\d+(?:\.\d+)?)',m.get('rules_primary',''),re.IGNORECASE)
            if not threshold:
                continue
            try:
                opened=datetime.fromisoformat(m['open_time'])
            except (ValueError,TypeError,KeyError):
                continue
            if not opened <= decision:
                continue
            options=[]
            for ts,b in bars[ticker].items():
                if not decision.timestamp()-7200 <= ts <= decision.timestamp():
                    continue
                try:
                    bid=float(b['yes_bid']['close']);ask=float(b['yes_ask']['close'])
                except (TypeError,ValueError,KeyError):
                    continue
                if 0 < bid <= ask < 1:
                    options.append((ts,(bid+ask)/2))
            if not options:
                continue
            _,price=max(options)
            candidates.append((abs(price-.5),ticker,price,float(threshold.group(1))))
        if candidates:
            _,ticker,p,threshold=min(candidates)
            result=markets[ticker].get('result')
            try:
                settled=datetime.fromisoformat(markets[ticker]['settlement_ts'])
            except (ValueError,TypeError,KeyError):
                continue
            if result not in ('yes','no') or settled <= decision:
                continue
            output.append({'event':event,'ticker':ticker,'decision':decision,'settled':settled,
                           'p':p,'forecast_minus_threshold':(forecast-threshold if direction == 'above' else threshold-forecast),'y':int(result=='yes')})
    return sorted(output,key=lambda row:(row['decision'],row['event']))


def evaluate(rows):
    scored=[]
    for row in rows:
        train=[x for x in rows if x['settled'] < row['decision'] and x['decision'] < row['decision']]
        if len(train)<20 or len({x['y'] for x in train})<2:
            continue
        x=np.array([[logit(np.clip(v['p'],1e-6,1-1e-6)),v['forecast_minus_threshold']] for v in train])
        y=np.array([v['y'] for v in train])
        model=LogisticRegression(C=1.0,max_iter=1000).fit(x,y)
        forecast=float(model.predict_proba([[logit(np.clip(row['p'],1e-6,1-1e-6)),row['forecast_minus_threshold']]])[0,1])
        scored.append((row['p'],forecast,row['y']))
    if not scored:
        return {'eligible_events':len(rows),'scored':0}
    p,q,y=np.array(scored).T;p=np.clip(p,1e-6,1-1e-6);q=np.clip(q,1e-6,1-1e-6)
    base=-(y*np.log(p)+(1-y)*np.log1p(-p));model=-(y*np.log(q)+(1-y)*np.log1p(-q))
    delta=model-base
    ci=None
    if len(delta)>=10:
        draws=np.random.default_rng(20261129).choice(delta,(2000,len(delta))).mean(axis=1)
        ci=np.quantile(draws,[.025,.975]).tolist()
    return {'eligible_events':len(rows),'scored':len(scored),'market_log_loss':float(base.mean()),
            'model_log_loss':float(model.mean()),'delta_log_loss':float(delta.mean()),
            'market_brier':float(np.mean((p-y)**2)),'model_brier':float(np.mean((q-y)**2)),
            'nominal_unadjusted_event_bootstrap_ci':ci}


if __name__=='__main__':
    store=RawStore();forecasts={}
    for payload,meta in store.iter_records('iem'):
        forecasts[meta['target_date']]=json.loads(payload)['data']
    result={'scope':'adaptive exploratory; publication timing and metadata unaudited; no holdout, costs or execution claim',
            'results':evaluate(construct(store.iter_records('kalshi'),forecasts))}
    out=Path('reports/kalshi/weather_forecast_exploratory.json');out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
