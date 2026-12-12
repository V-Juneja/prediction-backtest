# Weather forecast versus Kalshi market: exploratory protocol

Hypothesis: prior-day NWS GFS MOS Central Park temperature forecasts contain
information about next-day New York maximum-temperature contracts beyond the
market midpoint. This protocol is adaptive after earlier screens and will not
establish a confirmatory edge. Use archived KXHIGHNY data collected so far.

For each event, take the previous calendar day 12:00 UTC model run from IEM
station KNYC, and define a hypothetical decision at 18:00 UTC the same day.
Forecast feature: max 3-hourly MOS TMP in the target New York local calendar
day minus the contract's threshold. This is not exactly the official daily
maximum; it is a proxy. Market quote: most recent hourly bid/ask close by the
decision, no more than two hours old, 0 < bid <= ask < 1. Select one threshold
contract per event, closest midpoint to 0.50 with ticker tie-break; never choose
using outcome. Require open before decision and resolved binary outcome.

Fit sklearn logistic regression with L2 C=1, unscaled predictors [market logit,
forecast-minus-threshold] on strictly earlier resolved events, minimum 20 prior
events with both outcomes; score each later event once. Compare log loss and
Brier against same-event market midpoint. Bootstrap event-level paired log-loss
difference with 2,000 draws, seed 20261129; interval is exploratory and
unadjusted. Do not fit a model on an evaluation event or use an unobserved later
candle. Do not touch existing synthetic or NBA holdouts.

Limitations: MOS runtime is model initialization, not verified publication time;
the six-hour buffer is an assumption, not proof of data availability. Archived
market metadata can be revised. Forecast grid intervals can miss the exact daily
maximum, and source/contract station equivalence is not certified. Same-time
quotes may not be executable; no fees or trading profit are modeled. Overlapping
weather regimes may correlate events. The sample is selected and small; this
cannot establish significance, a live edge, or profitability.

After observing only 16 eligible events and zero scored events, expand archived
weather market coverage to up to ten pages of 100 contracts and collect forecast
runs for additional dates. This is an adaptive availability repair after seeing
sample size, not an independent holdout; unchanged model and scoring rules apply.
