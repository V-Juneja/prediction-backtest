# Related implementations

## Adaptive Edge Control

`src/pp/aec.py` is a port of `aec-research/code/aec/adaptive_edge_control.py` from a separate local repository. It preserves the v18 control equations, defaults and `update(r, gross)` interface, and adds validation, `multiplier()` and a copied history.

The controller takes resolved after-cost excess returns from a full-size shadow ledger and its gross exposure. Its output controls the next exposure decision. Updating at entry, or feeding exposure-scaled returns back into the controller, changes those semantics and can introduce lookahead.

Tests compare frozen outputs from the original controller over positive returns, drawdown, zero exposure and recovery. No standalone license was recorded in the source repository; the port was made at its owner's direction. That attribution is separate from any rights to the source repository's research data.

## NBA forecast exports

The optional F4 adapter accepts timestamped forecasts from a separate `sports-analysis` project. It does not import that project's model code. Retrospective prediction files without availability timestamps are rejected for matched historical questions.

The export schema and timestamp checks are documented in [MODELS.md](MODELS.md). The source project's accuracy or backtest results are not results for this engine. Underlying sports and odds data need their own access and redistribution terms.
