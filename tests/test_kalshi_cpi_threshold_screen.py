import json

from scripts.kalshi_cpi_threshold_screen import screen


def test_only_higher_bid_crossing_lower_ask_counts():
    markets={'markets':[{'ticker':'KXCPI-A-T0.1','event_ticker':'KXCPI-A','rules_primary':'increases by more than 0.1%'},
                        {'ticker':'KXCPI-A-T0.2','event_ticker':'KXCPI-A','rules_primary':'increases by more than 0.2%'}]}
    def candle(t,bid,ask):
        doc={'ticker':t,'candlesticks':[{'end_period_ts':1,'volume':'2','yes_bid':{'close':bid},'yes_ask':{'close':ask}}]}
        return (json.dumps(doc).encode(),{'url':'/candlesticks'})
    records=[(json.dumps(markets).encode(),{'url':'/historical/markets'}),
             candle('KXCPI-A-T0.1',.30,.35),candle('KXCPI-A-T0.2',.40,.45)]
    result=screen(records)
    assert result['pair_hour_checks']==1 and result['crossed_checks']==1
    assert result['examples'][0]['apparent_gap']==.05
