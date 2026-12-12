# Adaptive exploratory weather-event consistency screen

After the earlier negative screens, test whether the hourly YES ask/bid closing
quotes of a complete, mutually exclusive set of KXHIGHNY integer-temperature
buckets ever add to less/more than the $1 settlement value. Verify bucket rules
from the returned contract text: one strict less-than bound, one strict
greater-than bound, and inclusive integer ranges covering each integer between
with no gaps or overlap. Use only events with all expected bucket candles at the
same hourly end timestamp, 0 < bid <= ask < 1 and positive hourly volume for
every bucket. Report minimum sum of asks, maximum sum of bids and counts of
apparent crossed opportunities. No tuning or fees. This is a diagnostic only:
hourly closing quotes need not be simultaneous, displayed size/queue/latency,
fees, holds, rule amendments, and actual fills are unknown. Thus apparent gaps
are not verified arbitrage or an executable edge. Results are adaptively chosen,
no holdout or inferential claim. Archive metadata may be revised.

## Adaptive minute-bar follow-up

After seeing apparent hourly gaps, select the ten listed lowest hourly ask sums
from `reports/kalshi/weather_consistency_exploratory.json` (selection is
explicitly adaptive), deduplicate event/hour, retrieve 1-minute candles for each
contract across each selected hour, and recheck the same exhaustive-bucket,
positive-volume, valid bid/ask, equal-minute rule. Report the number of
selected event-hours with any apparent gap and the number of matched minutes.
Minute candles still do not prove quotes were simultaneous within the minute or
that size was executable; no fee, queue, depth, latency or market-impact data.
No profitability, significance, arbitrage or live order claim is permitted.
