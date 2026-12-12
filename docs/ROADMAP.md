# Roadmap

Step 1 is implemented: package scaffold, setup, configuration, hardware detection,
related-work inventory, and smoke tests. Step 2 implements the pure core math
modules and their unit tests. Step 3 implements immutable data storage, offline
source parsers, a terms-gated Manifold adapter, seeded synthetic paths and hashed
as-of snapshot builds. Live collection is blocked as documented in BLOCKED.md.
Step 4 implements the offline evaluation harness and counterfactual leakage tests.
Step 5 implements 15 as-of forecasters and synthetic validation; step 6 implements offline external-model adapters; step 7 implements the history-only ensemble and paper backtest; step 8 implements pre-registration, parallel development trials and cumulative corrections; step 9 implements artifact-only development reports and a rerun command; steps 10 and 11 are implemented offline, with clean-copy execution still network-blocked and research success not met.

| Step | Work | Status |
| --- | --- | --- |
| 1 | Scaffold, setup, hardware, base docs | Implemented |
| 2 | Scoring, de-vig, calibration, ensemble, sizing, AEC, clustering | Implemented |
| 3 | Immutable storage, synthetic data, source adapters, hashed builds | Implemented offline; live collection blocked |
| 4 | As-of evaluation, walk-forward, locked holdout, bootstrap, leakage checks | Implemented offline; research holdout untouched |
| 5 | Forecaster protocol, F0, F1, feature-logit hypotheses, F7 | Implemented offline |
| 6 | F2, F3, F4 adapters | Implemented offline; live use/provenance blockers in BLOCKED.md |
| 7 | Cost-realistic backtest, cluster caps, AEC, paper logs | Implemented offline; synthetic engineering tests only |
| 8 | Pre-registration, parallel runner, correction, first hypotheses | Implemented; synthetic sanity run only, holdout untouched |
| 9 | Reports, rerun command, evidence-based strategy pitch | Implemented; paired model ablations preserve archived bootstrap blocks; fallback clusters confined to cash accounting; cash-risk results BLOCKED without real data; holdout untouched |
| 10 | Independent evaluation and clean-copy reproduction | Implemented offline; independent verification passes; clean-copy setup blocked by package-index DNS/network access |
| 11 | Leakage audit, final checkpoint and blocker list | Completed offline; feature/registry coverage and test-reference checks; success NOT met |
| 12 | Data package portability | Verified |

| Forecaster | Phase | Status |
| --- | --- | --- |
| F0 | De-vigged market baseline | Implemented |
| F1 | Base-rate/Bayesian model | Implemented |
| F2 | Pinned, budget-gated cached Jev API | Mock-tested; live blocked by scope/terms and setup; zero default budget |
| F3 | Local logit decision model | Optional shared-prefix logits, raw cache, history Platt calibration; Qwen license reviewed; weights absent |
| F4 | NBA walk-forward model | Read-only timestamped export bridge; historical exports lack availability provenance |
| F5 | Category models with licensed free data | Pending source terms checks |
| F6 | Timestamped evidence and structured extraction | Pending |
| F7 | Related-contract consistency checker | Implemented; ex-ante group metadata required |

Next category/evidence candidates (not collected or implemented in step 6):

- F5: NOAA GHCN daily observations / NWS API forecasts; FRED vintage-aware ALFRED and BLS release calendars; licensed sports results for Elo ratings. Check each source terms, vintages, availability and rate limits before use.
- F6: permitted timestamped evidence retrieval with immutable fetch logs, temperature-0 strict-schema extraction and a Bayesian update. Retrieval/publication times must precede forecasts. No paid extraction or training without authorized budgets and terms.

Offline completion of steps 9–11 does not establish market edge. The locked
holdout remains unevaluated. User inputs still needed: writable `.git` (or a user
commit), permitted real-money data, TypeSafe/Jev scope clarification with a key,
pinned version and positive budget, a licensed timestamped NBA export, and optionally
the local-model extra and cutoff evidence. See [BLOCKED.md](BLOCKED.md) and the
[final checkpoint](CHECKPOINTS.md) for exact conditions. F5/F6 remain future work.
