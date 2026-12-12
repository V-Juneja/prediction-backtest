# Preregistered exploratory cross-market screen

Population: first 30 archived contracts returned for each of KXHIGHNY (weather),
KXCPI (inflation) and KXBTC (Bitcoin), collected with bounded API requests.
One lexicographically selected contract per event, with 60-minute candles.

Before viewing results, test two fixed directional rules: (1) momentum: direction
of previous close-to-close midpoint move, (2) reversal: its opposite. At the
same close cross the quoted bid/ask; exit at the next close crossing bid/ask.
Valid quotes require 0 < bid <= ask < 1 and positive candle volume; three bars
must be consecutive hourly closes. For each event report mean hypothetical
pre-fee return per signal; show unweighted event-mean returns and an event-block
bootstrap 95% percentile interval (2,000 draws, seed 20261129) only when at
least 10 independent event clusters exist. Do not calculate or assert a
confirmatory p-value; these exploratory intervals are not adjusted for the six
category/strategy comparisons. Report counts per event and category.

Same-close execution assumes impossible zero delay; OHLC bar-close quotes do
not establish depth, queue position, or fills. Fees, slippage, latency and market
impact are omitted. Positions can overlap. This is an optimistic diagnostic,
not the original outcome-forecasting h_momentum model, no locked holdout, no
point-in-time metadata audit, no general market claim or live-trading signal.

## Post-screen expansion (2026-11-29)

After seeing negative first-page results, collect the first three pages of 30
contracts for weather and CPI and rerun the identical calculations. This is an
adaptive exploratory follow-up; it is not independent confirmation and the
original first-page results remain recorded. No success, significance, or
profitability claim will be made from this expansion. The raw prior pages remain
immutable and duplicate observations are deduplicated by market and time.
