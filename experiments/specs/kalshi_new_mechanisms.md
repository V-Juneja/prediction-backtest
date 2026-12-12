# Adaptive exploratory ideas — fixed before running

Created after inspecting first-page negative momentum/reversal screens. This is
an adaptive exploratory round and not independent confirmation. Universe: first
three 30-contract historical pages per KXHIGHNY and KXCPI and available KXBTC
sample. Select lexicographically first contract per event; valid non-crossed
bid/ask close with positive volume and consecutive hourly timestamps.

1. Volume-shock continuation: if current candle volume exceeds twice the mean of
   the preceding 12 valid consecutive hourly candles and its midpoint rose/fell
   from the previous close, trade in that direction. Mechanism: unusually heavy
   information-driven trading might continue to move a price.
2. Round-number anchoring: if midpoint is within 3 cents of 0.50 but not equal,
   bet on movement toward 0.50 over the next hour. Mechanism: clustering of
   orders around a salient probability may temporarily pull prices toward it.

For both, cross the current bar-close ask/bid and cross the next close bid/ask.
Zero-latency entry is optimistic; no fees, impact, queue, or fill guarantees.
Report signal and event counts and unweighted event-level mean return. For at
least ten events, 2,000 event-block bootstraps with seed 20261129 supply a
nominal unadjusted descriptive 95% interval. This round includes six new
category/strategy comparisons in addition to earlier searches; no unadjusted
interval establishes a statistically significant edge. No holdout is touched.

## Wider adaptive coverage
After observing negative initial results, collect up to ten pages of 30 archived
markets for each weather and CPI series and the KXBTCD Bitcoin daily series.
Fetch candles only, not trade pages, and rerun the same fixed rules. This is an
additional adaptive exploratory look, not independent confirmation. Record
all earlier results; do not claim significance or profitability from this look.
