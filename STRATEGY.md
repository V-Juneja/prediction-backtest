# Prediction Portfolio — research strategy pitch

**Status: DEV walk-forward; holdout untouched. The success stopping rule is NOT met.**

Prediction Portfolio tests whether several imperfect forecasters can improve on
the de-vigged market probability for binary contracts. It combines independent
forecasts in log-odds space, fits weights only on earlier resolved questions, then
calibrates on a separate later historical window. The default ensemble uses the
market, a Bayesian base-rate model, favorite-longshot bias correction and related
contract consistency checks. Hosted decision models and local logit models are
optional members with explicit availability and provenance gates.

The proposed edge comes from systematic probability errors: overpaying for remote
outcomes, underpricing favorites, delayed information absorption and incoherent
related prices. These are testable mechanisms, not established market anomalies
in this dataset. A calibrated blend should capture complementary errors while
avoiding excessive confidence in any single model.

Positions use fractional Kelly after fees, spread and slippage, with minimum net
edge, probability uncertainty shrinkage, finite liquidity and per-contract caps.
Cluster caps reserve exposure across contracts sharing an event. Adaptive Edge
Control updates on resolved shadow returns and reduces exposure when the
strategy's own edge weakens. Trading remains simulation or timestamped paper
accounting; funded accounts are never connected.

Every hypothesis is pre-registered. Monthly walk-forward fits use only labels
resolved before each fold; counterfactual tests perturb future information to
audit leakage. The primary comparison is paired log-loss difference against the
market, with scheduled-close-week bootstrap intervals and cumulative Holm
correction across full development attempts, including repeats and adaptive
blends. Brier score, reliability diagrams, category/price/horizon slices and
costed accounting complement the primary metric. A frozen contract-level final
holdout is reserved for one confirmation evaluation after development selection.

Current evidence is **synthetic DEV walk-forward only**, from the generated
[benchmark](reports/synthetic/benchmark.md). The market's log loss on the longest
reported development sample is **0.567085**. Momentum's full development log loss
is **0.556406**, a difference of **-0.010679**, with paired interval
**[-0.018670, -0.003380]**.
The default full strategy was killed at screening: its partial DEV log loss is
**0.570874**, against **0.565753** for the market on those same screen rows.
Those different evaluation samples must not be compared directly. Cumulative
Holm/BH values and verdicts live only in the generated benchmark.

The same-row Jev alone / local model alone / full strategy comparison is
**BLOCKED**. Jev requires permitted access and an explicit budget; local weights
and contamination provenance are unavailable. No holdout result exists yet.
Synthetic and Manifold rows cannot produce cash-market PnL in the simulator, so
these runs establish neither profitability nor AEC's trading benefit. Strategy
archives now preserve bootstrap probability standard errors. All five model
ablations have paired DEV comparisons in the generated report; cash-risk ablations
remain BLOCKED without eligible real-market observations.

Principal risks are data leakage, historical metadata revisions, correlated
contracts, resolution ambiguity, non-executable prices, model contamination and
overfitting through repeated selection. Permitted real-market history and the
missing decision-model benchmarks are the highest-value next inputs. A fund-facing
success claim requires the full strategy to beat both market and Jev on the single
locked holdout, survive multiplicity correction and deliver positive simulated
profit after realistic costs across most periods. None is proven today.
