import json

from scripts.kalshi_momentum_screen import screen


def test_screen_uses_one_contract_per_event_and_crosses_spread():
    markets = {'markets':[{'ticker':'A', 'event_ticker':'E'}, {'ticker':'B','event_ticker':'E'}]}
    bars = []
    for t,bid,ask in [(0,.40,.42), (3600,.50,.52), (7200,.54,.56)]:
        bars.append({'end_period_ts':t,'volume':'10','yes_bid':{'close':bid},'yes_ask':{'close':ask}})
    records = [(json.dumps(markets).encode(), {'url':'https://x/historical/markets'}),
               (json.dumps({'ticker':'A','candlesticks':bars}).encode(), {'url':'https://x/candlesticks'}),
               (json.dumps({'ticker':'B','candlesticks':bars}).encode(), {'url':'https://x/candlesticks'})]
    result=screen(records)
    assert result['markets']==1 and result['signals']==1
    assert abs(result['mean_per_contract_before_fees']-.02)<1e-12
