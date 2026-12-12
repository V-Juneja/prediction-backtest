# Architecture

The platform separates probability estimation, portfolio accounting and execution evidence. None of these layers may silently substitute for another.

```mermaid
flowchart TD
    S[Source adapters or synthetic generator] --> R[Immutable raw response + SHA-256]
    R --> N[Validated contracts and price observations]
    N --> A[Backward as-of feature joins]
    A --> T[Chronological folds]
    T --> M[Fresh forecaster fitted on resolved history]
    M --> P[Label-free current inputs]
    P --> E[Matched-row proper scores and block intervals]
    A --> Q[Price and payoff hypothesis]
    Q --> C[Cash/event-cap replay]
    Q --> X[Supplied arrival-time book scenarios]
    X --> U[Complete or unhedged modeled execution]
```

## Module boundaries

- `pp.data.schema` validates market identity, timestamps, binary outcomes and prices.
- `pp.data.store.RawStore` stores compressed response bytes and rejects hash mismatches on read.
- `pp.data.build` selects prices at or before the forecast time and exposes an explicit feature list.
- `pp.harness.AsOfView` copies resolved history; labels and post-event diagnostics are removed from prediction inputs. A feature's original publication timestamp still has to be authenticated by its adapter.
- `walk_forward_predict` instantiates a new model per fold and restores caller random-generator state.
- `pp.scoring` supplies proper probability scores; `paired_block_bootstrap` keeps each chosen dependence block intact.
- `pp.research.replay` reserves acquisition cash and event capacity until exit. Supplied entry prices are hypotheses, not inferred fills.
- `pp.research.execution` evaluates displayed-depth scenarios for sequential per-leg FOK orders, returning unhedged exposure when a later leg fails.

## Tradeoffs

The research scripts remain explicit and scoped rather than presenting all strategies as interchangeable plug-ins. Weather, economic releases and sports require different temporal inputs and payoff rules. A common simulator helps accounting consistency but cannot establish a common information set or liquidity model.

The public demo deliberately uses synthetic inputs so it runs without exchange credentials or redistribution of exchange data. The historical case study is presented separately, with its missing evidence recorded rather than replaced by artificial depth.
