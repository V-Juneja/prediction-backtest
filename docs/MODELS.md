# Models

Reviewed 2026-11-29. No paid calls, weight downloads, or fine-tuning performed.
Hardware sizing remains Apple M4, 16 GiB unified RAM (docs/HARDWARE.md).
STRATEGY.md is absent in the inherited scaffold; its pitch belongs to step 9.
A read-only search of `/Users/vj/*/README*` found no TypeSafe/Jev documentation.
No environment files, credentials, or unrelated private documents were searched.

| Model | License / parameters | Training cutoff | Use |
| --- | --- | --- | --- |
| Jev `jev-1.14.0`, `jev-1.13.0` | Hosted proprietary; parameter count undisclosed | Undisclosed | Adapter/mock tests only; no live calls |
| `Qwen/Qwen2.5-0.5B-Instruct` | Apache-2.0; 0.49B total, 0.36B non-embedding | Not published precisely in reviewed card; config `MODEL_TRAINING_CUTOFFS` is `None` | Default optional frozen F3 model; no weights installed |
| Tiny randomly initialized GPT2 test instance | Transformers code Apache-2.0; about 30k randomly initialized parameters | N/A; no pretraining or data | Optional offline numerical test only; no downloaded test checkpoint |
| F4 seasonal NBA ensemble | User-requested bridge; no standalone repository code license found; sklearn estimators, parameter count depends on fitted trees | Explicit `trained_through_ts` per export row required | Timestamped export bridge only; inherited exports not admitted |

## F2: official protocol and terms

Sources: [introduction](https://docs.typesafe.ai/introduction),
[models/pricing](https://docs.typesafe.ai/models),
[OpenAPI reference](https://docs.typesafe.ai/api/system-one.md),
[legal index](https://docs.typesafe.ai/legal), and
[Master Customer Agreement](https://typesafe.ai/legal/mca), September 23, 2026.
Docs identify exact semantic-version IDs, distinct from moving aliases.
Text requests use POST `https://api.typesafe.ai/v1/systemone`, Bearer auth,
`state`, `model`, and named `questions`. The binary type is `noul`, with the
YES probability at `answers.<name>.noul`, not the confidence field.
Both reviewed versions cost $0.042 per million input tokens; outputs are free.
Standard limits: 64k tokens/request and 32k/question. No long-context header used.
Only the reviewed host is accepted; arbitrary credential-forwarding URLs fail.

MCA 4.2 assigns output rights to the customer; 9.3 requires independent evaluation.
However, 2.3(b) restricts distillation, imitation training, and developing a similar
or competing product/service using the services or outputs. The planned Jev-like
local model makes this project's scope ambiguous. **Live transport is disabled**
until scope/permission is clarified. Injection exists for offline mock testing,
not permission to bypass terms. No Jev outputs train F3 or its calibrator.
The public website terms alone do not establish API rights.

`JEV_MODEL_VERSION` must be explicitly set to `jev-X.Y.Z`; no default alias.
`JEV_API_KEY`, version, base URL and `PP_BUDGET_USD` use `get_secret`.
Cache keys cover canonical provider, model version, endpoint and exact JSON body;
headers/credentials are excluded. Hits precede spending and credentials checks.
Cache files publish atomically without replacement and include UTC fetch time.
A process-locked, fsynced append-only ledger reserves the entire default context
cap ($0.002688/call) before mock dispatch. This is a conservative spend ceiling,
retained after uncertain failures/crashes; there are no automatic retries or
refunds. Cache `cost_usd` records this ceiling, not an invoice. Actual token usage
is preserved in the unmodified response. Budget defaults to zero, rejects NaN,
infinity and negative numbers, and cannot be exceeded by concurrent reservations.
No actual account authorization or balance was inspected.

Both registered variants include question, rules and as-of date. Only
`f2_jev_with_price` includes price. Missing setup/budget produces a blocked
walk-forward result (`result.attrs['status'] == 'blocked'`), discarding partial
predictions so an incomplete cohort cannot masquerade as a complete experiment.
No experiment runner exists yet; step 8 must persist this status in its registry.

## F3: optional logit readout

The [official Qwen card](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct)
verifies Apache-2.0 and parameter counts. The card cites a September 2024 release,
which **does not establish an exact training cutoff**. Unknown cutoffs flag every
row contaminated. `contamination_flags` also flags missing creation times and
creation at/before a known cutoff. Future cutoff entries require source evidence.
F2 likewise has no known cutoff; the harness emits `contaminated=True` for it.
Step 9 must show all-row and uncontaminated-only F2/F3 metrics separately; claims
must use the latter. Currently no uncontaminated F2/F3 cohort can be established.
No holdout has been consumed or scored in this step.

Use `pip install -e '.[local]'` to opt in. Libraries load only when constructing
LocalDecisionModel, never at package import. Auto device prefers CUDA, then MPS,
then CPU; fp16 on accelerators, fp32 on CPU. The M4/16 GiB default is 0.49B and
batch size 4: about 0.98 GB fp16 weights (1.96 GB fp32), leaving room for runtime
and KV state. Context overflow raises; there is no silent truncation. Large
contexts can still require smaller batches. No CPU model-worker duplication.

The prefix contains system instructions and as-of context and is encoded once.
Each batch copies/expands its KV cache, right-pads suffixes with attention masks,
and gathers the last real token's logits. Deduplicated Yes/No token variants are
summed in log space, normalized over those two classes. Multi-token variants are
explicitly recorded and use their first token. Full-prefix batched scoring is
available with `decide(..., use_cache=False)`. Conditional option scores are raw,
not established calibrated probabilities. A history-only Platt fit calibrates
cached raw scores; insufficient history preserves raw probabilities.

Resolved upstream weight commit hashes, dtype, device, prompt version, complete
question/rules/as-of input and model ID enter raw-cache identity. Supply `revision`
to LocalDecisionModel for an explicitly frozen download; otherwise the loaded
commit is captured. No remote model code executes. Non-default downloads refuse
until license review is implemented for that model. The test injects a locally
initialized GPT2 and tokenizer, so it requires no model download or third-party
training data. It compares shared-prefix, full-prefix and singleton scores to
1e-3 and checks prefix reuse. Run it with:

```bash
.venv/bin/python -m pytest -q -m local_model tests/test_f3_local.py
pp f3-score --model Qwen/Qwen2.5-0.5B-Instruct --limit 100
```

`f3-score` reads `data/derived/snapshots.parquet` (override `--input`) and evaluates
questions in vectorized batches, grouped by identical as-of context. It does not
train weights, evaluate outcomes or consume the holdout token. Only use permitted
development inputs. Cached scores skip inference; resolving the local model's
commit still initializes its model instance.

## Open reference

[SemIf / formerly OpenJev](https://github.com/TheoLeeCJ/SemIf-OpenJev) is a
reference runtime, not Jev weights. Its
[license](https://raw.githubusercontent.com/TheoLeeCJ/SemIf-OpenJev/master/LICENSE)
is MIT (copyright 2026 TheoLeeCJ). No code or weights were copied or run. Its
underlying models retain separate licenses and cutoff/contamination requirements.
There is no claim that this readout reproduces proprietary Jev training.

## F4: read-only NBA bridge

Inspected `~/sports-analysis/src/nba_model.py` and `data/SOURCES.md` read-only.
Its walk-forward routine trains on strictly earlier seasons, but existing saved
CSV forecasts have no independently auditable forecast availability timestamp.
Importing the whole module also changes sys.path and depends on vendored pyreadr.
Rather than infer historical availability, the bridge accepts only an explicit
`PP_NBA_PREDICTIONS` CSV export with `home_team`, `away_team`, `game_date` (ISO
Eastern calendar date), `home_p`, `available_ts`, `trained_through_ts`,
`game_start_ts`. The timestamps must be UTC-aware or UTC-parsable and satisfy
training < availability < tipoff. Only availability <= snapshot < tipoff can match.

Parser: category `NBA` (case-insensitive), exact question
`Will BOS beat NYK on 2026-11-29?`, with uppercase 2–3 letter team codes matching
the export (aliases must be normalized upstream). Reversed teams complement
home_p; unmatched dates/questions/categories return market_p. Latest available
export wins. Missing provenance on a matched NBA question raises
ForecasterUnavailable. No source repository was edited, no data redistributed,
and no historical timestamp fabricated. See DATA_SOURCES.md and BLOCKED.md.
