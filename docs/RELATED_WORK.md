# Related work

Read-only inspection on 2026-11-29. Both directories were readable; no commands
were run from those repositories and no files there were modified.

## ~/aec-research

Read `code/aec/adaptive_edge_control.py`. It provides `AdaptiveEdgeControl` and a
backward-compatible `AdaptiveInstinct` alias. The controller consumes completed
strategy excess returns after costs from a full-size shadow ledger plus gross
exposure, and supplies the next period's exposure multiplier. Homeostasis,
threat-gate/shield recovery, and viability loops jointly control exposure.
The docstring says defaults were selected on 2001–2012 data in the v18 study.
Potential reuse in step 2: preserve the lagged update and shadow-ledger semantics.
No code was imported, copied, or executed. Check reuse licensing before porting.

## ~/sports-analysis

Read `README.md`, `src/collect_odds_snapshots.py`, and the opening model/feature
code in `src/nba_model.py`. The README describes chronological season-by-season
NBA evaluation, pregame Elo/form/rest and lagged box features, and logistic,
forest, boosting, and ensemble candidates. It documents pre-registration,
Eastern-week paired bootstrap, Holm/BH correction, frozen forecasts, and a
single-use final holdout token. It reports no established edge over the market;
its accuracy figures are not evidence of prediction-portfolio performance.

The odds collector appends JSONL snapshots with UTC fetch time, event/start time,
teams/status, and ESPN scoreboard/pickcenter odds (provider currently described
as DraftKings). It fetches scoreboard/summary endpoints and excludes some
presentation fields. No requests were made by this inspection. Terms must be
reviewed before any future collection or reuse of data.

The model file defines base, box, rotation, chemistry, continuity, matchup,
schedule, weather, and availability feature sets; it uses sklearn estimators and
a vendored pyreadr dependency. Potential reuse in step 6: adapt the walk-forward
forecaster and timestamp registry patterns after a full leakage/license review.
Nothing was ported in step 1.

## Step 2 AEC port

`src/pp/aec.py` now ports `~/aec-research/code/aec/adaptive_edge_control.py`
with attribution, preserving every control equation, default, parameter name,
and `update(r, gross)` signature. It adds validation, `multiplier()`, and a copied
history of `(active_count, risk_normalized_ewma_mean, viability_z, multiplier)`.
This user-requested local port is not the fallback EWMA-z re-implementation:
original warmup starts at full exposure, and all three original loops remain.
Inputs are resolved after-cost excess returns and gross exposure from an
unmodified full-size shadow ledger; the resulting multiplier applies to the next
exposure decision. Feeding outcomes at placement would introduce lookahead.

The tests include frozen outputs obtained from a read-only run of the original
controller across positive returns, drawdown, zero exposure, and recovery. The
original file was not modified. No standalone license was found at the related
repository root; this is the user's explicitly requested local reuse, not a claim
of an open redistribution license.
