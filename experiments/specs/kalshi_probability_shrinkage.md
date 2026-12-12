# Adaptive exploration: probability overconfidence

After observing earlier negative execution screens, test the distinct mechanism
that extreme market prices overstate outcome certainty. On the first ten pages
of KXHIGHNY, KXCPI and KXBTCD, choose the lexicographically first contract per
event. Fix decision time at reported open_time + 24 hours, and use the latest
hourly candle close no later than that time and no more than two hours stale.
Require that the market has not yet settled by decision time and that it has a
binary final result. Candidate probability = .9 * price + .05; baseline = price.
Clip both to [1e-6,1-1e-6]. Report count, log loss, Brier and mean paired log-loss
difference, plus 2,000 event-block bootstrap percentile 95% interval with seed
20261129 when >=10 events are available. No tuning, no train fit, no fee or
profit claims. One observation per event. Archived open_time and metadata may
have been revised; trade-price candle closes are not executable quotes. This
adaptive test follows earlier exploration and has no untouched holdout or
multiple-testing correction; it cannot establish a validated edge.
