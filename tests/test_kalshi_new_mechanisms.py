import json

from scripts.kalshi_new_mechanisms import screen


def test_volume_and_anchor_use_past_signal_and_next_quotes():
    rows=[]
    for i in range(14):
        bid, ask = (.43,.45) if i < 12 else ((.48,.50) if i == 12 else (.52,.54))
        rows.append({'end_period_ts':3600*i, 'volume': '30' if i == 12 else '10',
                     'yes_bid':{'close':bid}, 'yes_ask':{'close':ask}})
    market={'markets':[{'ticker':'KXHIGHNY-A','event_ticker':'event1'}]}
    data={'ticker':'KXHIGHNY-A','candlesticks':rows}
    records=[(json.dumps(market).encode(),{'url':'/historical/markets'}),
             (json.dumps(data).encode(),{'url':'/candlesticks'})]
    strategies=screen(records)['KXHIGHNY']['strategies']
    for name in ('volume_shock','round_anchor'):
        assert strategies[name]['events']==1 and strategies[name]['signals']==1
        assert abs(strategies[name]['mean_event_return_before_fees']-.02)<1e-12
