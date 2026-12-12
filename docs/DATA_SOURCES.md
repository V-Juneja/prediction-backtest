# Data sources

Reviewed 2026-11-29. This repository is personal, non-commercial research only;
API access does not confer redistribution or commercial model-training rights.
The user confirmed written permission for Kalshi research on 2026-11-29; the scope of that permission has not been independently reviewed. Raw responses stay local and ignored.

## Polymarket — collection BLOCKED

- Terms: https://polymarket.com/tos (effective August 11, 2026), prohibited-conduct
  section disallows automated data gathering/extraction. No fetcher is implemented;
  callable fetch entry points refuse access until separate authorization is established.
- Docs: https://docs.polymarket.com and
  https://docs.polymarket.com/_llms/en/api-reference.txt (Gamma/CLOB OpenAPI links).
  Public endpoint documentation does not override the terms. No assumption of a
  data license, including for personal research.
- Hosts: `gamma-api.polymarket.com`, `clob.polymarket.com`. Robots checks at
  `/robots.txt` failed: web tool inaccessible, local DNS unavailable. Permission
  is UNKNOWN, never interpreted as allow. Published limits at
  https://docs.polymarket.com/api-reference/rate-limits: Gamma 4,000/10s overall,
  markets 300/10s; CLOB 9,000/10s overall, prices-history 1,000/10s. These are
  technical ceilings, not collection permission. No market/history requests made.
- Candidate coverage: closed binary real-money markets and YES-token history;
  incomplete old-token histories and changed close dates can bias samples.
- Parser mapping (synthetic fixtures only; NOT verified against live JSON): `id`
  -> `polymarket:{id}`, `question`, `createdAt` -> created, `endDate` -> scheduled
  close, `closedTime` -> resolution proxy (closure is not proof of resolution).
  `description` -> rules, `slug` -> event URL, first `events[].id` -> event;
  category from event category, market category, then first tag label.
  Only outcomes ordered `[Yes, No]` pass. Terminal `outcomePrices=[1,0]` / `[0,1]`
  produce labels; all others remain unknown. This terminal-price inference requires
  independent resolution verification before evaluation. `clobTokenIds[0]` is
  associated with YES only after checking the outcome order; live ordering remains
  unverified. History `t` is Unix seconds, `p` the YES price. No paired NO series
  exists here, so single-price de-vig only clips endpoints, not an estimated spread.
  Lifetime/current `volume` and `liquidity` are retained only as `post_volume` and
  `post_liquidity`; snapshot features never read them.

## Manifold — API permitted, live collection blocked by environment

- Terms: https://docs.manifold.markets/terms (January 31, 2026), sections 2–3;
  API docs/license: https://docs.manifold.markets/api (Usage Guidelines/Licensing).
  Personal/non-commercial projects and research via the public API are permitted.
  Commercial AI/ML training requires a separate data license. No site scraping,
  rate-limit bypass, redistribution license, or commercial reuse is assumed.
- API host: `api.manifold.markets`. `/robots.txt`: local DNS failed; web retrieval
  inaccessible on review. UNKNOWN. Client fails closed until robots is available
  (404/410 means no published robots rules; 401/403 prohibits access).
- Limit: 500 requests/minute/IP; client default 0.2 seconds/request/host (300/min),
  with Retry-After/backoff. Markets and bets use `limit<=1000`, `before` ID cursor.
  The CLI caps each pagination stream at `--max-pages`; truncated histories must
  not be treated as complete, and stale snapshots are dropped.
- Coverage: public resolved BINARY YES/NO play-money questions only, excluding MKT,
  CANCEL and unresolved. `id` -> `manifold:{id}`; `createdTime`, `closeTime`,
  `resolutionTime` -> UTC timestamps from Unix milliseconds; question/url retained;
  `groupSlugs[0]` -> category if present, otherwise unknown; event unset.
  List responses may omit descriptions: rules empty if absent, never invented.
  `description` (structured JSON if needed) -> rules. `is_real_money=False`.
  Bets: `contractId`, `createdTime`, `probAfter` -> contract, timestamp, YES price.
  Exclude limit orders (their mutable fills/probAfter may be updated after creation)
  and redemption records. Duplicate timestamps deterministically keep last ID
  after sorting IDs; pagination duplicates are removed. This loses intramillisecond
  order. User identifiers may occur in local immutable raw API responses; never
  included in derived data. Current close/category/rules are not versioned; no
  historical availability is asserted. This build cannot prove metadata was known
  at a historical snapshot; evaluation must audit it before research claims.

## Metaculus — candidate ONLY, no collection

- Terms: https://www.metaculus.com/terms-of-use/ ; docs:
  https://www.metaculus.com/api/ . Terms page reviewed, but no data license approved.
  Allowed research/commercial use and rate limits NOT established for this project.
- Candidate coverage: forecast questions/resolutions, not necessarily tradable
  prices. Fields/mapping not approved. Robots for `www.metaculus.com` not checked
  because collection is out of scope. No fetcher or endpoint calls.

## PredictIt — candidate ONLY, no collection

- Terms: https://www.predictit.org/terms-and-conditions (no readable text returned
  by review tool). License/allowed use and rate limits remain unverified.
- Candidate coverage: real-money political contracts. Fields/mapping not approved.
  Robots for `www.predictit.org` not checked; no fetcher or collection.

## Kalshi — authorized bounded research sample

The user confirmed written permission directly on 2026-11-29. The documented
API and data terms remain applicable; permission scope was not independently
reviewed. The read-only collector requires `--kalshi-written-permission` and
stores immutable compressed responses and SHA-256 sidecars locally. It never
places orders. Sources: https://docs.kalshi.com/getting_started/historical_data,
https://kalshi-public-docs.s3.amazonaws.com/Kalshi-Developer-Agreement.pdf and
https://kalshi-public-docs.s3.amazonaws.com/kalshi-data-terms-of-service.pdf.

A bounded KXNBAGAME historical sample retrieved 100 contracts from 50 events,
99,269 trade records (mostly truncated to 1,000 per contract), and 11,614 hourly
candles. Each raw trade-page sidecar records a next cursor; absence of complete
history must not be treated as full coverage. Trades are prints, not quotes;
hourly OHLC is not executable depth. `close_time` and archived metadata may
reflect later revisions and cannot automatically define a no-lookahead decision
time. No frozen holdout or full H_momentum test was performed.

Run a bounded sample with `.venv/bin/pp fetch --source kalshi
--kalshi-written-permission --max-contracts 10 --max-pages 2`. The explicit flag
confirms authorization for this use; it is not a general license grant.

## Synthetic — locally generated

Project-generated fixtures and hourly price paths; no external data or terms,
robots/rate limits not applicable. `synthetic:{id}`; UTC created/close/resolution,
category, shared event IDs, binary labels, hourly YES prices. Seed and parameters
are recorded in build manifests. Efficient mode uses a constant latent probability:
with slope=1 and noise=0 the market is a calibrated martingale for its terminal
Bernoulli label. General mode uses a Gaussian latent-logit random walk. Efficient mode is
constant because a free Gaussian logit random walk would not be an efficient
terminal-outcome probability forecast: expit is nonlinear.
Synthetic results are engineering checks, never evidence of a real trading edge.

## Step 6 NBA bridge — no collection or redistribution

Read-only provenance source: `~/sports-analysis/data/SOURCES.md` and
`src/nba_model.py`. SportsDataverse hoopR code is MIT; its underlying ESPN/NBA
team boxes retain provider rights, not automatically the code license. The related
repo describes seasons 2002–2027 (2027 partial), prior-game-only features, and
seasonal walk-forward fitting. It also identifies an MIT NBA Line Sheet code
archive whose per-row sportsbook sourcing/quote times are incomplete. Neither
source's commercial data rights are established here. No odds, scores, model
exports or Kalshi records were copied or collected. NBA export use is blocked
until licensed provenance and availability timestamps are supplied; no new HTTP
requests, robots decisions or rate-limit assumptions are involved. Future source
collection needs its own terms/robots review. See MODELS.md for export schema.

Jev outputs stay in a local ignored response cache. TypeSafe MCA 4.2 assigns
outputs to the customer, subject to 2.3 restrictions on similar/competing service
development and imitation training. Live output collection is blocked for this
scope; no model training on Jev, Polymarket, Manifold or unlicensed data occurs.

### Cross-category bounded collection

The collector was extended with `--series` and `--market-pages`; its
`--max-contracts` value is the page size for Kalshi, not a total cap. The first
three pages of 30 archived weather and CPI contracts and the first page of 30
Bitcoin contracts were requested. Each trade history is limited to one page,
and hourly candles do not establish executable fills. The event-universe and
point-in-time metadata are not certified. See experiments/LOG.md and
reports/kalshi/ for the descriptive screens and limitations.

### Iowa Environmental Mesonet MOS research sample

The archived GFS Model Output Statistics API at
https://mesonet.agron.iastate.edu/mos/ was queried for historical KNYC runs and
stored as immutable raw responses with hashes under ignored `data/raw/iem/`.
The site describes the archive as available for research. Model runtime is an
initialization timestamp, not independently verified publication time; station
forecast maxima and the contract's official resolution source differ. The six-hour
availability lag in the exploratory test is unverified. Review current source
terms and research-use rights for any intended commercial usage.
