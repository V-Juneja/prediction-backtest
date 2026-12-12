from scripts.kalshi_weather_live_snapshot import top


def test_best_bid_requires_valid_price_and_positive_size():
    assert top([['0.2','10'],['0.4','2'],['0.8','0'],['1.2','1'],['bad','1']]) == (0.4,2.0)
    assert top([]) is None
