# Checkpoints

## Phase 1 (historical, as of that step) — scaffold (2026-11-29)

Built the src-layout package, CLI placeholders, TOML/environment configuration,
setup script, hardware detection, and base documentation. Copied the build prompt
verbatim. Related repositories were inspected read-only and remain unmodified.

Key numbers: Apple M4, 10 physical/logical cores, 16 GiB RAM, 10 recommended workers;
40% weight budget permits at most 3,435,973,836 FP16 parameters or 13,743,895,347
INT4 parameters before runtime overhead. No optional model packages installed.

Validation: 2 smoke tests pass; `ruff check src tests` passes; hardware CLI and all
8 placeholder exit codes pass. Config defaults/budget override and absent-secret
checks pass. Prompt bytes match the original. Secret/data ignores are checked.

Setup limitation: `bash scripts/setup.sh` created `.venv` but dependency installation
failed because this sandbox cannot resolve PyPI. Retrying with a temporary wheelhouse
recovered read-only from the local pip cache reached the missing `pytest-cov`
dependency, which is not cached. Installed the runtime package, pytest, and ruff
from those cached wheels to run the checks, and created `.env` from the blank example.
The full default setup remains unverified until PyPI access or a complete offline
wheelhouse is available; the script still requests exactly `.[dev]`.

Next: finish setup verification with dependency access, then step 2 core math.
Research runs, the rerun script, and forecasters are deferred to their planned steps.

Commit limitation: staging failed with `Unable to create .git/index.lock:
Operation not permitted`; the session exposes `.git` read-only. Changes remain in
the working tree, including `data/README.md`, which needs `git add -f` because its
parent directory is ignored. No commit or push was made.

## Phase 3 (historical, as of that step) — immutable data and as-of snapshots (2026-11-29)

Implemented canonical UTC schemas, exclusive raw writes with verified SHA-256
sidecars, a paced read-only HTTP client with cached robots decisions and bounded
Retry-After/backoff, offline source parsers, a permitted-use Manifold API adapter,
seeded hourly synthetic data, vectorized backward as-of features, and parquet
builds with local/tracked manifests. Added `pp fetch` and `pp build`; all other
later-step research commands remain placeholders. No performance experiments run.

Validation: 179 tests pass, one live API test deselected by default; ruff passes.
Default tests forbid unmarked HTTP calls. Synthetic JSON fixtures are invented.
A price one second after a snapshot cannot change any feature; deleting all later
prices also leaves the snapshot unchanged. Feature allow-list and label/post_
perturbation tests pass. Returns/volatility match an independent hand computation.
Raw overwrite/tampering, robots refusal, 403 stop, bounded retries, both forms of
Retry-After, and bounded/cursor pagination are tested offline.

Two independent CLI builds with default seed 0 each produced 2,000 markets,
549,629 hourly prices and 5,342 snapshots; all three parquet hashes matched.
Snapshot builds now use the config's horizons `[24, 72, 168]` hours and maximum
staleness of 6 hours, recorded in every manifest's `build_params`. A CLI regression
test overrides both settings and checks the built snapshots and manifest values.
The standalone builder defaults also match these configuration defaults.

- markets: `0b811e2ce2133165ca2c97aa1a9184cdc10c3d681b21b1341e2ecdc0fe9670d1`
- prices: `e3ba15c09682d1203c5d87e3f435d6a839b6d421716f20509adcf3ba6612ed47`
- snapshots: `e57caa18f1fa6978a1e6569b5f3402b00c33deaa9df4064456d8a5c7e2e7e3ca`

Live counts: Polymarket 0 markets/0 prices (current terms prohibit automated
extraction; fetch entry points refuse without issuing market requests). Manifold
0 markets/0 prices: `pp fetch --source manifold --max-pages 1 --max-contracts 300`
stopped before market collection because API-host DNS failed during the robots
check. No robots permission is assumed. Exact live Polymarket mappings/token
ordering remain unverified. Kalshi was neither contacted nor collected. Source
terms, candidate-only sources and limitations are in DATA_SOURCES.md/BLOCKED.md.

Synthetic design correction: a Gaussian logit random walk is not an efficient
conditional terminal probability even at slope=1/noise=0. That special mode uses
constant latent paths for an exactly calibrated null; general paths retain the
requested logit random walk. Revised historical close times/rules/categories are
not versioned by these APIs; no metadata-availability claim is made.

STRATEGY.md is absent from the supplied working tree; no pitch was invented in
this data-only step. Existing scaffold/core-math files were already uncommitted.
The git metadata is read-only in this environment: no raw/derived files are staged,
and commit creation remains blocked. Manifests identify the available HEAD; they
must be regenerated after committing the implementation in a writable checkout.

## Phase 8 (historical, as of that step) — pre-registration and parallel experiments (2026-11-29)

Implemented 19 round-1 TOML specs, canonical hash pre-registration, append-only
journals, process-pool screening/full runs, frozen development holdout assignment,
artifact verification, per-attempt prediction archives, optional uncontaminated
metrics and cumulative Holm/BH over every full trial for the dataset. Blocked or
failed full attempts count as p=1. New hypotheses use market age, tail calibration
varying with horizon, and last-quote staleness; feature/formula and counterfactual
no-lookahead checks pass. Physical-core default: Apple M4 / 10 cores / 16 GiB.

Executed `pp build --synthetic`, `pp register --all`, `pp run-all --data synthetic`
and `pp finalize --data synthetic --round r1-synthetic`. Built 2,000 contracts /
549,629 prices / 5,342 snapshots; snapshot SHA-256 is
`7028efee9b393c535c808f589e4264d8b0fd86cd950931e38b905c8a20b8dac5`.
Frozen holdout: 400 contracts; no `HOLDOUT_USED.json` exists. Full development
predictions contain 3,639 rows over 72 close-week blocks. All 33 trials have earlier
matching registrations: 19 screens, 13 ordinary full runs and one new survivor
blend. Final verdicts: 1 PASS, 13 FAIL, 4 KILLED, 2 BLOCKED.

Synthetic-only key numbers (model minus market log loss; negative favors model):

| Experiment | Log loss | Difference / 95% block CI | Holm p | Verdict |
| --- | --- | --- | --- | --- |
| Market on common full rows | 0.567085 | — | — | Baseline |
| h_momentum | 0.556406 | -0.010679 / [-0.018670, -0.003380] | 0.034983 | PASS |
| h_meanrev | 0.559433 | -0.007652 / [-0.014185, -0.001753] | 0.051974 | FAIL |
| Survivor blend | 0.566964 | -0.000121 / [-0.009712, 0.010534] | 1.000000 | FAIL |

Default full_strategy was killed at screening (difference +0.005121). Jev/local
were logged blocked. No improvement exceeded the 5% investigation trigger;
maximum full improvement was 1.88%. The shared leakage audit passes, but default
synthetic prices have zero staleness and no logical ladders, so those hypotheses
cannot be meaningfully distinguished here. No real data exists from step 3;
Polymarket remains terms-blocked and Manifold robots/access and historical metadata
provenance remain blocked. No collection restrictions were bypassed. No PnL or
real-market success claim is made; holdout evaluation and later steps are deferred.

Additional leakage investigation: a stale last-quote fixture found that rv_7d
previously depended on whether future observations extended hourly resampling.
The builder now explicitly extends trailing hourly bins through snapshot time
using past prices. Future-deletion tests pass with nonzero staleness; rebuilding
the complete default synthetic data leaves the snapshot hash and frozen lock
unchanged. Recorded trials remain valid without rerunning or rewriting them.

Commit remains blocked: `git add` cannot create `.git/index.lock` (Operation not
permitted). All requested journals, specs and the lock exist in the working tree.

Final validation: `.venv/bin/python -m pytest -q` reports 302 passed, 2 deselected;
`.venv/bin/ruff check src tests` passes. Both required shell artifact checks pass.
Worker-count determinism includes identical prediction parquet hashes at 1 versus
2 workers. An additional journal audit verifies all 20 registrations, all 33
matching earlier trial registrations, all 14 full-trial Holm/BH values, matching
current data hashes, and 400 untouched holdout contracts.

Step 8 review fixes: individual runs now reject datasets differing from the
registered spec before data loading; process-pool runs select only specs for the
requested dataset. Survivor finalization resumes from matching registration and
full-trial records after interruptions, preserving the frozen spec and append-only
journals without repeating completed trials. Regression tests exercise both
interruption boundaries and both dataset entry points. Validation: 306 passed,
2 deselected; Ruff passes; artifact checks pass. All 33 existing trials have
matching earlier registrations with identical spec hashes and datasets. Existing
research journals were left unchanged; no holdout evaluation occurred.

## Phase 9 — reports, rerun and strategy pitch (2026-11-29)

Implemented artifact-only reporting with verified prediction hashes, benchmark
CSV/Markdown, same-row three-way availability, reliability plots, exploratory
slices, paired model ablations and costed paper accounting. Reports read archived
DEV predictions and never access or evaluate the holdout. Missing external
predictions, cash-eligible observations or uncertainty inputs remain BLOCKED.

Added `scripts/rerun.sh` and updated the README, strategy pitch, next experiments
and roadmap. Multiple reruns occurred after the implementation. Each rerun
appends full attempts and therefore changes cumulative Holm/BH values and verdicts.
Identical registrations remain a no-op; repeated trials remain in the correction
family. Cumulative Holm/BH values are not quoted here; see reports/synthetic/benchmark.md (regenerated by scripts/rerun.sh).

Synthetic engineering checks, DEV walk-forward, not market evidence: the following
per-trial metrics come from the current `reports/synthetic/benchmark.csv`, using
exactly the number formatting in `reports/synthetic/benchmark.md`. Differences
are model minus same-row market log loss; raw_p is p_one_sided. The momentum and
FLB rows are archived full-stage trials. No full-stage full_strategy row exists:
it was killed at screening, so its archived partial DEV screen is labelled below.
These different evaluation samples must not be compared directly.

| Forecaster | Stage | log_loss | mean_diff | ci_lo | ci_hi | raw_p | n | n_boot | seed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| h_momentum | full | 0.556406 | -0.010679 | -0.018670 | -0.003380 | 0.002499 | 3639.000000 | 2000.000000 | 12345.000000 |
| h_flb | full | 0.564152 | -0.002933 | -0.007979 | 0.001793 | 0.120440 | 3639.000000 | 2000.000000 | 12345.000000 |
| full_strategy | screen | 0.570874 | 0.005121 | -0.003015 | 0.013037 | 0.883058 | 1795.000000 | 2000.000000 | 12345.000000 |

Review corrections preserve bootstrap standard errors in prediction archives,
require cash-eligible rows for risk comparisons, and require nonzero stored
uncertainty for shrinkage comparisons. Accounting fallback clusters are added to
a separate copy and never change statistical bootstrap blocks. Model ablations
use intersecting archived prediction keys and matching evaluation settings.
Vs-F0 metrics use archived bootstrap settings; vs-Jev pairwise corrections form
a separate family. Tests check archived metrics, bootstrap blocks, missing-input
gates, artifact tampering and costed accounting without consuming the holdout.

The same-row Jev/local/full comparison remains BLOCKED. Synthetic observations
cannot establish cash profitability or AEC benefit. No real-data report or
holdout result exists; the success stopping rule is NOT met. Independent evaluation
and clean-checkout reproduction remain deferred to later steps.

Documentation review: removed cumulative statistics and attempt counts, retained
only report-matching per-trial numbers, and added documentation regression tests.
No research rerun or report regeneration was performed during this documentation
review; the trial journal and holdout were left unchanged. Git metadata remains
read-only, so a commit requires a writable checkout.

## Step 10 — Independent verification and clean-copy reproduction

Added `pp export-preds` with deterministic sorted gzip CSV output, full-over-screen
trial selection shared with reporting, archive hash checks, and recorded bootstrap
settings and block IDs. Only the synthetic export is stored under reports;
non-synthetic exports are restricted to ignored `data/derived/` paths.

Added an isolated stdlib-only metric/bootstrap implementation and `pp verify`,
which propagates its exit status. Both the standalone verifier and CLI verification
PASS on the current synthetic benchmark. All point metrics meet the requested
tolerance; independent whole-block bootstrap intervals and p-values meet their
sampling tolerances. Blocks use canonical sorted order for reproducible sampling
independent of CSV order. Tests cover deterministic exports, trial selection,
archive tampering, allowed imports, CLI exit propagation, and rejection of a
benchmark log-loss perturbation. Small bootstrap samples can exceed the requested
sampling tolerances; no tolerance was widened for these samples.

`bash scripts/repro_clean.sh` was run and exited nonzero during setup because pip
could not access its package index. Exact failure:

```text
Failed to establish a new connection: [Errno 8] nodename nor servname provided, or not known
ERROR: Could not find a version that satisfies the requirement setuptools>=68 (from versions: none)
ERROR: No matching distribution found for setuptools>=68
```

The script copied tracked and unignored working-tree files without cloning,
removed its temporary directory on failure, and did not modify original research
artifacts. The copy's rerun and exact comparison of at least five matching full
trials remain unverified until pip has network access. Setup's network requirement
and verification commands are documented in README. No original-repo rerun or
holdout evaluation was performed; the original trial journal is unchanged.

Validation: the full test suite PASS, including `tests/test_repro.py` and
`tests/test_doc_numbers.py`; Ruff PASS over `src`, `tests`, and `scripts`.
Shell syntax validation PASS. Clean-copy reproduction remains network-blocked
as described above, rather than a claimed successful rerun.


## Step 11 — Final checkpoint: leakage audit and blockers

Completed the offline package, as-of data builds, forecasters, calibrated ensemble,
cost-aware paper simulator, pre-registered DEV evaluation, archived reporting and
independent metric verification. Added a programmatically enumerated leakage audit
for every feature and registered forecaster, with cross-cutting controls and
resolvable covering-test references. Documentation checks now cover this final entry.
Clean-copy reproduction is implemented but its execution remains blocked by package
index DNS/network access; no successful clean-copy rerun is claimed.

The best reported full-stage DEV synthetic result versus same-row F0 is
`h_momentum`: mean_diff **-0.010679**, paired-block 95% CI
**[-0.018670, -0.003380]**, raw p **0.002499**. These exact per-trial values
come from the archived trial bootstrap displayed in
`reports/synthetic/benchmark.md`. This is **synthetic engineering evidence only**;
it establishes neither market edge nor cash profitability. The full strategy was
killed on its partial DEV screen. Cumulative corrections remain in the generated
benchmark and are not quoted here.

**Success stopping rule: NOT met.** No permitted real-money data is available,
the locked holdout is unevaluated, and Jev is blocked. The required same-question
Jev/local/full comparison and cost-realistic real-market confirmation do not exist.
No research rerun, holdout evaluation, paid call, trade, push or git-metadata write
was performed in this step. The remaining user-supplied inputs are exactly:

1. **(a)** A writable `.git` so the work can be committed, or commit the working
   tree yourself. The session exposes git metadata read-only.
2. **(b)** A permitted real-money data source or licensed export with historical
   availability provenance. Polymarket terms prohibit automated extraction;
   Manifold is play money with DNS/robots unavailable. Kalshi requires your own
   written consent delivered directly by you, not via files, or a licensed export;
   collection, storage and training remain forbidden without that authorization.
3. **(c)** TypeSafe/Jev scope clarification under MCA 2.3(b), plus `JEV_API_KEY`,
   a pinned `JEV_MODEL_VERSION` and `PP_BUDGET_USD>0`. Live transport remains
   disabled and the default paid budget remains zero.
4. **(d)** A licensed, timestamped NBA prediction export via `PP_NBA_PREDICTIONS`
   for F4, including training, availability and game-start provenance.
5. **(e)** Optionally, the `[local]` extra installed plus evidence of the Qwen
   training cutoff for F3. Current snapshots omit creation timestamps, so a cutoff
   alone cannot certify uncontaminated rows; the audit records this fail-closed limit.

## Step 12 — Portable data package and clean reproduction

Root-anchored `/data/*` ignores storage while allowing `data/README.md` and all
nine Python source files under `src/pp/data/` into the portable inventory.
`repro_clean.sh --list-files` exposes the exact NUL-delimited copy inventory;
ignored tracked files are excluded too. Regression tests copy that inventory,
import `pp.data.build` in isolation, and check exclusion of raw, derived, cache,
and secret files, including accidentally tracked storage and secrets.

The default clean reproduction command encountered package-index DNS failure.
Using existing local dependency wheels, the final script completed successfully:

```bash
PIP_NO_INDEX=1 PIP_FIND_LINKS=/private/tmp/pp-step12-wheelhouse bash scripts/repro_clean.sh
```

The fresh editable install imported `pp.data.build` from its own copy; independent
point-metric and block-bootstrap verification passed; **15 matched full trials**
had exact metric equality under the unchanged comparison requirements. The local
wheelhouse is an environment resource, not part of the portable repository.
Earlier network-blocked clean-copy results above are historical.

Validation: **324 passed, 2 deselected**; Ruff and shell syntax checks passed.
`git check-ignore -v src/pp/data/__init__.py` returned 1 with no output, as expected;
the portable inventory contains all nine data-package sources and only the README
under root storage. No ignored raw data or secrets were copied. The original
trial journal and holdout lock were unchanged, and no holdout was consumed.

## Step 12: portable data package

Portability verification of the existing fix; command outputs are saved in
`/tmp/pp_step12_portability.json`, `/tmp/pp_portable.txt`, and
`/tmp/pp_step12_repro.txt` for this session.

- `git check-ignore -v src/pp/data/__init__.py src/pp/data/build.py src/pp/data/sources/manifold.py`
  exited 1 with no output: none of these package sources is ignored.
- `git check-ignore -q data/raw/example.json.gz` exited 0: root storage is ignored.
- `bash scripts/repro_clean.sh --list-files | tr '\0' '\n' > /tmp/pp_portable.txt`
  exited 0. `find src/pp/data -name '*.py'` exited 0 and found nine Python files;
  all nine appear in the portable list, with none missing.
- The portable list contains no path matching
  `^data/(raw|derived|cache)/`, `\.parquet$`, `^\.env$`, `__pycache__`, or
  `\.venv/`: storage, caches, secrets and virtual environments are excluded.
- `.venv/bin/python -m pytest -q tests/test_repro.py` exited 0: five tests passed.

No code fix was needed. The existing root-anchored `/data/*` and
`!/data/README.md` rules and `portable_files()` function passed unchanged.
`tests/test_doc_numbers.py` already selects every heading naming step 9 or later,
including this entry, so no test change was needed. No research rerun was invoked
in the original repository. `.git` is read-only, so nothing could be committed.

Final verification: `.venv/bin/python -m pytest -q` exited 0 with 324 passed and
two deselected; `.venv/bin/ruff check src tests scripts` exited 0. Outputs are
saved in `/tmp/pp_step12_pytest.txt` and `/tmp/pp_step12_ruff.txt`.
`cmp experiments/trials.jsonl /tmp/pp_trials_before.jsonl` exited 0: the trial
journal is unchanged.
