from scripts.kalshi_weather_consistency import bounds, complete


def test_weather_ranges_must_be_exhaustive_and_disjoint():
    good=[bounds('less than 64'), bounds('between 64-65'), bounds('between 66-67'), bounds('greater than 67')]
    assert complete(good)
    assert not complete([good[0],good[2],good[3]])
    assert not complete([good[0],good[1],(65,67),good[3]])
    assert not complete([(None,63),(64,65)])
