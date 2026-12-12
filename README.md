# Prediction Market Research Lab

[![Tests](https://github.com/V-Juneja/prediction-port/actions/workflows/tests.yml/badge.svg)](https://github.com/V-Juneja/prediction-port/actions/workflows/tests.yml)

**A Python research platform for contract-level forecasting, chronological model evaluation, and execution-aware strategy testing.**

The research question: **does an apparent edge survive information timing, transaction costs, and incomplete execution?**

The distinguishing feature is an explicit evidence boundary: a price signal is not a fill, and a simulated fill is not a verified trade. The repository combines a forecasting harness with a real-data case study that illustrates why that distinction matters.

## Try it in a few minutes

Python 3.11 or newer. No API keys, funded account, or private dataset required for the demo.

```bash
git clone https://github.com/V-Juneja/prediction-port.git
cd prediction-port
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
python -m pp.demo
python examples/execution_risk.py
python -m pytest -q
```

The demo fits three forecasting baselines through the same expanding-window harness, scores their common chronological test rows, and writes predictions, metrics, and a calibration chart to `reports/portfolio/demo/`. The data are **synthetic**: the run demonstrates the evaluation pipeline, not real-market outperformance. A frozen example is shown below; use a separate output directory to compare reruns.

```bash
python -m pp.demo --seed 42 --contracts 600 --bootstrap 500 --output /tmp/prediction-demo
```

![Synthetic forecasting calibration and log loss](reports/portfolio/demo/calibration.png)

## What is implemented

| Component | Implementation |
| --- | --- |
| Contract data | Typed/validated market and price tables; binary outcomes; as-of joins and fixed feature allow-list |
| Provenance | Immutable compressed API records, timestamps, source URLs and SHA-256 sidecars |
| Forecasting | Market baseline, Beta-Binomial cell shrinkage, logistic recalibration, optional ensemble and external adapters |
| Evaluation | Fresh models per chronological fold; labels resolved strictly before training cutoff; log loss, Brier score and reliability curves |
| Uncertainty | Paired whole-block bootstrap, multiple-comparison utilities, explicit single-use holdout controls |
| Portfolio replay | Cash reservations, event exposure caps, equal-unit multi-leg bundles, fee rounding and slippage sensitivity |
| Execution scenarios | Per-leg fill-or-kill depth walking, stale/future-book rejection and explicit unhedged-leg outcomes |

## Real-data case study: nested thresholds

For two otherwise matching thresholds `L < H`, buying **YES above L + NO above H** pays at least $1 under the modeled common settlement scenarios. That is only useful if both legs can be acquired for less than $1 after costs.

A bounded historical study found:

| Sample | Eligible pair-time checks | Conditional replay P&L after modeled fees |
| --- | ---: | ---: |
| CPI hourly archive, 22 events | 41,741 | $0.28 |
| CPI minute follow-up of hourly anomalies | 29 | $0.14 |
| BTC minute sample, four settlement times | 5,868 | $0.00; no gross opportunities |

The replay used a $10,000 bankroll, a $100/event cap, at most 100 pairs, and the first qualifying entry per event. The samples overlap and their profits must not be added. A one-cent-per-leg entry allowance eliminated every qualifying primary-sample entry. Historical series-specific fees were not authenticated; the standard taker formula with conservative cent rounding was assumed.

**Verified two-leg fills: none demonstrated. Actual execution P&L and fill rate: unknown.** Candles do not establish simultaneous depth, queue position or order acknowledgements. The minute follow-up is adaptively selected, not independent validation. Raw exchange data are not redistributed here.

See the [case study](docs/portfolio/CASE_STUDY.md), [compact evidence](reports/portfolio/nested_threshold_summary.json), and [local-archive replay](scripts/kalshi_nested_threshold_replay.py).

## Why execution deserves its own test

```mermaid
flowchart LR
    A[Contract rules and payoff relation] --> B[After-fee price signal]
    B --> C{Contemporaneous book evidence?}
    C -->|Missing| D[Fill feasibility unknown]
    C -->|Available| E[Walk depth at each leg arrival]
    E --> F{Both legs filled?}
    F -->|No| G[Unhedged exposure; no guaranteed profit]
    F -->|Yes| H[Conditional bundle accounting]
    H --> I[Actual order and fill records needed for verification]
```

`examples/execution_risk.py` holds the prices constant and changes only the second leg's available depth. One share less than required can leave the first leg exposed. The scenario model consumes supplied snapshots; it does not invent books from candles, estimate queue priority, or claim to reproduce actual matching-engine behavior.

## Repository map

```text
src/pp/
  data/          schemas, source adapters, as-of features and provenance
  forecasters/   probability models and optional external interfaces
  harness/       time-safe folds, leakage tests, bootstrap and holdout controls
  research/      cash-funded replay and sequential depth scenarios
  demo.py        portable, deterministic forecasting experiment
scripts/         research collectors, scoped replays and verification tools
tests/           offline unit, integration, temporal and accounting checks
examples/        minimal execution-risk walkthrough
reports/portfolio/  small published demo and summarized historical evidence
experiments/specs/  research specifications; historical working journals excluded
docs/portfolio/    architecture, methodology, data contract and résumé notes
```

Start with [architecture](docs/portfolio/ARCHITECTURE.md), [methodology](docs/portfolio/METHODOLOGY.md), [data contract](docs/portfolio/DATA_CONTRACT.md), and [résumé/interview notes](docs/portfolio/RESUME.md). The [research guide](docs/RESEARCH_GUIDE.md) preserves the earlier research workflow; collectors and extended historical experiments require separately available local archives and are not part of the credential-free demo.

## Reproducibility and limits

- Default tests exclude network and optional local-model integrations. CI runs from a clean checkout on Python 3.11 and 3.12.
- The portable demo does not open the research holdout or use exchange outcomes. Seed, prediction hash, matched sample size and evaluation protocol are recorded in its metrics.
- Historical case-study metrics are a summarized local-archive result, not independently reproducible from the public repo alone. The replay code is published; raw inputs require appropriate access and matching archived terms.
- Fees are a sensitivity model, not an audited time-varying historical schedule. The replay engine assumes supplied bundles fill; the separate depth scenario module explicitly models leg failure.
- There is no live order routing, verified profit claim, or assertion that a strategy is ready for funded deployment.

## Development

```bash
python -m pytest -q
python -m ruff check src/pp/demo.py src/pp/research/execution.py tests/test_portfolio_demo.py tests/test_execution_scenarios.py examples
```

See [contributing](CONTRIBUTING.md) for the distinction between portable tests and local-archive research, and [data/source policy](docs/DATA_SOURCES.md) before collection. Code licensing is described in [LICENSE](LICENSE); third-party data and model terms remain separate.
