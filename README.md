# prediction-backtest

[![Tests](https://github.com/V-Juneja/prediction-backtest/actions/workflows/tests.yml/badge.svg)](https://github.com/V-Juneja/prediction-backtest/actions/workflows/tests.yml)

A Python backtesting engine for binary prediction-market contracts. It handles cash reservations, event exposure limits, multi-leg positions, fees and settlement accounting. Forecast evaluation and order-book scenarios are separate modules.

## Install

Requires Python 3.11 or newer.

```bash
git clone https://github.com/V-Juneja/prediction-backtest.git
cd prediction-backtest
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
```

## Replay a position

```python
from pp.research.replay import Leg, Order, simulate

# Hypothetical prices and settlement values, supplied by the caller.
order = Order(
    strategy="threshold_pair",
    event="example_event",
    entered=1,
    exited=2,
    legs=(Leg("lower", "yes", 0.45, 1), Leg("higher", "no", 0.50, 0)),
)
summary, trades = simulate(
    [order], bankroll=10_000, event_cap=100, contracts=100, slippage=0.01
)
```

`simulate` reserves cash until exit, caps shared event exposure and recomputes fees at the filled integer size. It assumes the supplied prices fill. For forecast-based strategies, `pp.backtest.run_backtest` also supports fractional Kelly sizing, cluster limits and exposure control.

`pp.research.execution.sequential_fok` walks supplied order books at each leg's assumed arrival time. A later leg can fail after an earlier one fills. The example below shows that case:

```bash
python examples/execution_risk.py
```

These are accounting and depth scenarios. Actual execution requires order acknowledgements and fill records; candle data cannot supply those.

## Forecast evaluation

```bash
python -m pp.demo --seed 42 --contracts 600 --bootstrap 500
```

The offline demo fits a market baseline, cell-level shrinkage model and logistic recalibration model in expanding monthly folds. Training uses outcomes resolved before each fold. It writes matched predictions, Brier scores, log loss, paired block-bootstrap intervals and a calibration plot to `reports/research/demo/`.

The inputs are synthetic. This run checks the evaluation code and does not measure real-market returns.

![Synthetic calibration and log loss](reports/research/demo/calibration.png)

## Historical example

A local Kalshi archive was used to test lower-threshold YES plus higher-threshold NO pairs. With matching settlement rules, the pair pays at least $1; entry costs must be below that amount after fees.

| Sample | Eligible pair-time checks | Conditional P&L after modeled fees |
| --- | ---: | ---: |
| CPI hourly, 22 events | 41,741 | $0.28 |
| CPI minute follow-up | 29 | $0.14 |
| BTC minute, four settlement times | 5,868 | $0.00; no gross opportunities |

The replay used $10,000 starting cash, a $100/event cap and at most 100 pairs. The CPI samples overlap. Adding one cent per leg removed every qualifying primary-sample entry. Fees use the standard taker formula with conservative cent rounding; historical series-specific schedules were not verified.

The archive does not establish simultaneous two-leg fills. Realized trading profit and fill rate are unknown. The CPI minute follow-up was selected from hourly anomalies, rather than held out. Raw exchange data are excluded from the repo, so the historical counts require the local archive to reproduce.

[Study details](docs/research/CASE_STUDY.md) · [Result summary](reports/research/nested_threshold_summary.json) · [Replay script](scripts/kalshi_nested_threshold_replay.py)

## Layout

| Path | Contents |
| --- | --- |
| `src/pp/research/` | Cash-funded replay and sequential depth scenarios |
| `src/pp/backtest.py` | Forecast-driven portfolio simulation |
| `src/pp/data/` | Schemas, source adapters, as-of features and response hashes |
| `src/pp/forecasters/` | Probability models and optional external adapters |
| `src/pp/harness/` | Chronological folds, holdout controls, bootstrap and leakage checks |
| `scripts/` | Collectors, scoped experiments and verification tools |
| `experiments/specs/` | Experiment definitions |
| `tests/` | Offline fixtures, accounting and temporal checks |

[Architecture](docs/research/ARCHITECTURE.md) · [Methodology](docs/research/METHODOLOGY.md) · [Data schema](docs/research/DATA_CONTRACT.md) · [Research commands](docs/RESEARCH_GUIDE.md)

## Tests

```bash
python -m pytest -q
```

The default suite excludes network and optional local-model tests. GitHub Actions runs the suite and examples on Python 3.11 and 3.12.

Collectors require their own data access and source checks. See [data sources](docs/DATA_SOURCES.md), [adapter limitations](docs/BLOCKED.md), and [contributing](CONTRIBUTING.md). Code is licensed under [MIT](LICENSE); external data retain their own terms.
