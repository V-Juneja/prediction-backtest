# Case study: when payoff logic does not become trading profit

## Hypothesis

If two contracts refer to the same underlying value at the same time and have thresholds `L < H`, then YES above L plus NO above H has a conditional minimum payout of $1. Below L the NO leg wins; above H the YES leg wins; between them both can win. Exact threshold equality, fallback rules, data sources, close times and settlement wording must be checked before forming a relation.

The hypothesis is tested at ask-equivalent prices: lower YES ask plus higher NO ask (one minus higher YES bid). Last-trade prices are not substituted for offers.

## Scope

The main archive scan covers eligible KXCPI hourly quotes across 22 events from October 2024 through September 2026. Pair-hour checks require positive candle trading volume on both legs, valid interior noncrossed bid/ask quotes, and timestamps before close and settlement. This is a sample of the locally collected archive, not the entire exchange history.

All 18 gross-crossing CPI pair-hours triggered minute follow-up: 36 cached API responses, one per contract/window. That adaptive subset contains 29 eligible pair-minute checks and 22 gross-crossing observations. They are repeated observations, not 22 independent trades.

The BTC extension reuses the existing selected threshold minute archive for four settlement times on October 5, 2026. It yields 5,868 eligible pair-minute checks and no gross crossings. It does not cover all Bitcoin contracts.

## Results

The primary replay takes the first profitable qualifying pair per event, with $10,000 starting cash, $100 event exposure and at most 100 equal-unit pairs, held through both settlements. Under the assumed standard fee model, hourly CPI returns $0.28 across two hypothetical bundles; its minute follow-up returns $0.14 across one. The samples overlap. The BTC sample produces no orders.

The minute trade buys 100 YES contracts at $0.93 and 100 NO contracts at $0.06. Purchases cost $99.00; modeled cent-rounded taker fees total $0.86; settlement pays $100.00. Conditional profit: $0.14. Capital is reserved until the later settlement. This is not an annualized return.

Adding one cent per leg to the entry price removes every qualifying primary-sample entry. An alternative diagnostic including zero-volume candles raises the CPI minute conditional replay to $0.28 across two bundles. Those zero-volume quotes still do not establish available depth.

## What the study does not establish

The archive contains candles, not contemporaneous two-sided depth across both contracts. Order acknowledgements and actual fills are absent. Neither a positive candle volume nor repeated crossed closes proves the pair could be executed. Verified fill rate and actual realized trading profit are unknown.

The standard taker formula is an assumed sensitivity model; historical series schedules and historical versions of settlement rules are not authenticated. The follow-up sample is adaptively selected and cannot be treated as a held-out test. No claim is made that the strategy loses everywhere, only that this bounded study does not justify deployment.

## Reproduction

The public repository contains the code and a compact summary with a digest of the source-hash list. Full historical reproduction requires the separate raw archive, the BTC selected-market metadata at `reports/kalshi/range_replication_v2/selected_markets.json`, and their applicable data permissions. A digest is an integrity reference, not proof of independent access or completeness.

With those local prerequisites:

```bash
python -m scripts.kalshi_nested_threshold_replay
# Optional read-only minute collection for uncached hourly crossing windows:
python -m scripts.kalshi_nested_threshold_replay --collect-minute
```

Run the portable forecasting and hypothetical book scenarios without those prerequisites:

```bash
python -m pp.demo
python examples/execution_risk.py
```

Those demos are explicitly separate from the historical financial result.
