# Evaluation methodology

## Forecasts

Use expanding chronological folds. A training outcome is admissible only when its resolution precedes the fold's start. Refit transformations on that training history. Current prediction inputs exclude outcomes, resolution timestamps and post-event fields. Compare model predictions with the market on identical contract/time/horizon keys.

Log loss and Brier score measure forecast quality; calibration curves compare probabilities with observed frequencies. A hit rate without acquisition prices cannot establish profitability. A forecast can improve a score without creating a tradable edge.

The offline demo compares the market, cell shrinkage and logistic recalibration. It uses one 24-hour snapshot per synthetic contract and a fixed seed. There is no model selection on a final holdout. The historical holdout controls exist separately and are not exercised by the demo.

## Uncertainty and model selection

The harness resamples paired per-row loss differences in whole scheduled-close week/event blocks. Dependence across those blocks can invalidate narrow intervals; use wider blocks when warranted. The module also provides Holm and BH adjustments for explicitly defined hypothesis families. The portable demo reports exploratory intervals without declaring a corrected winner.

## Economic accounting

Size purchases before seeing payouts. Reserve committed cash and shared event capacity until exit. Apply fees at the actual integer pair size, retaining costs that erase an apparent edge. Report entry-price sensitivity instead of silently treating midpoint or candle closes as executable asks.

The generic taker assumption is `ceil_cent(0.07 × N × p × (1−p))` for each leg. It is a conservative cent-rounded sensitivity model, not a verified schedule for every historical series/date. Other rounding conventions, multipliers, maker fees, rebates and exchange changes require versioned inputs.

## Evidence levels

| Level | Required evidence | Permitted conclusion |
| --- | --- | --- |
| Payoff relation | Exact terms, common underlying/time, boundary and fallback analysis | Conditional minimum payout |
| Candle signal | Timestamped historical bid/ask aggregates | Apparent quote discrepancy |
| Depth scenario | Supplied books at modeled order arrival, stale-data policy, price limits and quantity | Modeled per-leg fill feasibility |
| Verified execution | Order acknowledgements, actual fills, fees and settlement records | Observed trading P&L |

Displayed depth can disappear before a real order arrives. Snapshot simulation omits competing flow, hidden liquidity and exchange processing details. FOK on each leg does not make a cross-contract bundle atomic. If the first leg fills and the second fails, no guaranteed bundle profit may be reported. No liquidation profit is assigned without a separately supported unwind price.
