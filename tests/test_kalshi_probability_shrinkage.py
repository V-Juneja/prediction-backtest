import json
from datetime import UTC, datetime

from scripts.kalshi_probability_shrinkage import screen


def test_fixed_time_never_uses_later_candle():
    start=datetime(2026,1,1,tzinfo=UTC)
    t=int(start.timestamp())
    market={'markets':[{'ticker':'KXHIGHNY-A','event_ticker':'E','open_time':start.isoformat(),
                        'settlement_ts':'2026-01-04T00:00:00Z','result':'yes'}]}
    candles={'ticker':'KXHIGHNY-A','candlesticks':[
        {'end_period_ts':t+24*3600,'price':{'close':'0.8'}},
        {'end_period_ts':t+25*3600,'price':{'close':'0.1'}}]}
    records=[(json.dumps(market).encode(),{'url':'/historical/markets'}),
             (json.dumps(candles).encode(),{'url':'/candlesticks'})]
    result=screen(records)['KXHIGHNY']
    assert result['scored']==1
    assert abs(result['baseline_brier']-.04)<1e-12
    assert result['event_bootstrap_ci_unadjusted'] is None
