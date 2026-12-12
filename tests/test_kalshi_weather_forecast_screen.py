import json
from datetime import UTC, datetime

from scripts.kalshi_weather_forecast_screen import construct, evaluate


def test_decision_never_uses_future_price_or_model_run():
    date='2026-09-28'
    decision=int(datetime(2026,9,27,18,tzinfo=UTC).timestamp())
    market={'markets':[{'ticker':'KXHIGHNY-26SEP28-T71','event_ticker':'KXHIGHNY-26SEP28',
                        'open_time':'2026-09-27T14:00:00Z','settlement_ts':'2026-09-29T05:00:00Z',
                        'result':'yes','rules_primary':'greater than 71'}]}
    bar=lambda ts,bid,ask:{'end_period_ts':ts,'yes_bid':{'close':bid},'yes_ask':{'close':ask}}
    candle={'ticker':'KXHIGHNY-26SEP28-T71','candlesticks':[bar(decision,.4,.6),bar(decision+3600,.8,.9)]}
    records=[(json.dumps(market).encode(),{'url':'/historical/markets'}),
             (json.dumps(candle).encode(),{'url':'/candlesticks'})]
    forecasts={date:[{'runtime_utc':'2026-09-27T12:00:00','ftime_utc':'2026-09-28T18:00:00','tmp':70},
                     {'runtime_utc':'2026-09-27T18:00:00','ftime_utc':'2026-09-28T18:00:00','tmp':100}]}
    rows=construct(records,forecasts)
    assert len(rows)==1 and rows[0]['p']==.5 and rows[0]['forecast_minus_threshold']==-1
    assert evaluate(rows)['scored']==0


def test_contract_selection_does_not_use_future_resolution():
    decision=int(datetime(2026,9,27,18,tzinfo=UTC).timestamp())
    base={'event_ticker':'KXHIGHNY-26SEP28','open_time':'2026-09-27T14:00:00Z',
          'settlement_ts':'2026-09-29T05:00:00Z','rules_primary':'greater than 71'}
    a=dict(base,ticker='KXHIGHNY-26SEP28-T71',result='')
    b=dict(base,ticker='KXHIGHNY-26SEP28-T72',result='yes')
    def record(ticker,bid,ask):
        return (json.dumps({'ticker':ticker,'candlesticks':[{'end_period_ts':decision,
                'yes_bid':{'close':bid},'yes_ask':{'close':ask}}]}).encode(),{'url':'/candlesticks'})
    records=[(json.dumps({'markets':[a,b]}).encode(),{'url':'/historical/markets'}),
             record(a['ticker'],.49,.51),record(b['ticker'],.59,.61)]
    forecasts={'2026-09-28':[{'runtime_utc':'2026-09-27T12:00:00',
              'ftime_utc':'2026-09-28T18:00:00','tmp':70}]}
    assert construct(records,forecasts)==[]


def test_lower_tail_selects_less_than_rule():
    decision=int(datetime(2026,9,27,18,tzinfo=UTC).timestamp())
    base={'event_ticker':'KXHIGHNY-26SEP28','open_time':'2026-09-27T14:00:00Z',
          'settlement_ts':'2026-09-29T05:00:00Z','result':'yes'}
    a=dict(base,ticker='KXHIGHNY-26SEP28-T71',rules_primary='greater than 71')
    b=dict(base,ticker='KXHIGHNY-26SEP28-T64',rules_primary='less than 64')
    def rec(m):
        return (json.dumps({'ticker':m['ticker'],'candlesticks':[{'end_period_ts':decision,
                'yes_bid':{'close':.49},'yes_ask':{'close':.51}}]}).encode(),{'url':'/candlesticks'})
    records=[(json.dumps({'markets':[a,b]}).encode(),{'url':'/historical/markets'}),rec(a),rec(b)]
    forecasts={'2026-09-28':[{'runtime_utc':'2026-09-27T12:00:00',
              'ftime_utc':'2026-09-28T18:00:00','tmp':70}]}
    rows=construct(records,forecasts,direction='below')
    assert len(rows)==1 and rows[0]['ticker']==b['ticker']
    assert rows[0]['forecast_minus_threshold']==-6
