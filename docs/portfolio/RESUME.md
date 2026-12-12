# Résumé and interview notes

## Project title

**Prediction Market Research & Execution-Aware Backtesting**

Python · SQL · pandas · NumPy · scikit-learn · pytest · GitHub Actions

## Suggested résumé bullets

- Built a reproducible prediction-market research pipeline with contract validation, timestamped data provenance and SHA-256 integrity checks.
- Implemented chronological model evaluation with resolved-label cutoffs, market and shrinkage baselines, logistic recalibration, proper probability scores and paired block-bootstrap intervals.
- Analyzed 41,741 CPI pair-hour and 5,868 Bitcoin pair-minute observations for linked-contract arbitrage, measuring transaction-cost sensitivity and identifying missing execution evidence.
- Developed cash-constrained multi-leg replay and sequential order-book scenarios that expose unhedged risk when a later leg cannot fill.

Use two or three bullets according to the role. The synthetic forecasting demo is engineering validation, not an out-of-sample claim about actual exchange alpha. Do not list hypothetical returns as real profits or claim that private exchange data are publicly reproducible.

## Thirty-second explanation

“I wanted to know whether apparent prediction-market arbitrage survives real research constraints. I built a contract data pipeline, chronological forecasting harness and cost-aware replay. Most apparent opportunities disappeared after costs in the sample I studied, and the surviving candle signals could not establish simultaneous fills. I made that missing execution evidence explicit, and added depth scenarios showing how the first leg can remain exposed if the second fails.”

## What to demonstrate in an interview

1. Run the credential-free demo and explain why the market is the baseline.
2. Show the strict resolved-label cutoff in `AsOfView.history` and a temporal leakage test.
3. Explain log loss versus accuracy, dependence-block bootstrap intervals and selection bias.
4. Run `examples/execution_risk.py`: identical prices, different second-leg depth, different hedging outcome.
5. Walk through the CPI $0.14 conditional example and name the additional evidence needed to turn it into a verified result.

## Limitations to volunteer when relevant

Candle aggregates are asynchronous, depth disappears, fees vary, data publication timestamps need authentication, and the historical follow-up is selected rather than held out. These constraints guide the next experiment; they should not be hidden behind a Sharpe ratio.

## Next research milestone

A forward paper ledger of timestamped external probabilities and synchronized books, evaluated against a frozen baseline with queue/latency sensitivity. That milestone is not implemented or claimed as completed here.
