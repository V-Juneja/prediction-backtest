# Adaptive exploratory lower-tail weather forecast test

After seeing the upper-tail-only GFS MOS diagnostic, test a separately declared
lower-tail variant. Repeat its previous-day 12 UTC KNYC forecast, 18 UTC decision,
market quote freshness, selection, minimum 20 previously resolved events,
regularized logistic regression and 2,000 event-bootstrap rules. Restrict
contracts to rules saying the high temperature is less than a threshold; use
threshold minus forecast maximum as the forecast feature, so positive values
indicate stronger support for YES. Compare with the same-time market midpoint.
This is a new adaptive variant following multiple earlier looks, with archived
publication time, metadata revisions and execution unverified. No holdout,
multiple-testing correction, fees or trading-profit claim. Not confirmation.

Implementation correction: the first invocation mistakenly reused the upper-tail
rule parser and therefore did not test lower-tail contracts. Its duplicate output
is invalid and must not be interpreted as a lower-tail result. Corrected the
parser and added an explicit lower-tail contract-selection regression test before
rerunning. The discarded invocation is recorded as an implementation failure.
