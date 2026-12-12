# Adaptive live snapshot follow-up

Following historical candle gaps, take one bounded, read-only sample of all open
KXHIGHNY events returned in a single 100-market page. Require each event's rules
to form a complete disjoint integer-temperature partition. Fetch one order-book
snapshot per contract sequentially, recording independent request-start and
response-receipt timestamps. Compute YES asks as 1 minus best NO bids and YES
bids as best YES bids, including displayed best-level size; reject missing sides.
Report sum asks, sum bids and minimum best-level size. Make no orders.

The page may be incomplete; check cursor. Books are retrieved sequentially and
can change during collection, so quotes are not simultaneous and apparent
crossings cannot establish a fillable opportunity. Fees, latency, queue, per-leg
execution risk, allocation and market impact are not included. This is an
adaptive one-time diagnostic with no profitability or arbitrage claim.
