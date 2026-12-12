# Data contract

## Normalized markets and prices

`pp.data.schema` is the authoritative validator. `pp.data.build` constructs contract/horizon snapshots and its allow-list is the model-input contract.

| Table | Required concepts |
| --- | --- |
| Markets | Stable contract/source identity, question/category, creation/close/resolution timestamps, binary outcome and real-money flag |
| Prices | Contract identity, observation timestamp and YES price inside the permitted probability range |
| Forecast snapshots | Contract identity, forecast timestamp, horizon, backward-looking features and separately stored label availability |
| Raw sidecars | Original URL/parameters, fetch time and SHA-256 of uncompressed response bytes |

For example, a 24-hour snapshot for a contract closing at noon must use a price observed at or before noon the previous day. The later resolution is a scoring label, not a feature. A timestamp on a final API export does not establish when each metadata field first became knowable.

## Order books

`pp.research.execution.Book` contains an observation timestamp and positive integer ask sizes at prices strictly inside `(0,1)`. Asks must be expressed for the side being purchased. When converting YES/NO bid books, the adapter is responsible for correct side complementation and removal of the trader's own liquidity.

The scenario runner requires a book, limit and arrival time for each leg. It rejects missing, stale and future-dated books. It walks all displayed levels at or below the price limit. Insufficient depth rejects that leg; prior fills remain exposed.

Candlestick volume is historical turnover, not available order-book depth. No adapter converts volume into an assumed fill size.

## Public distribution

Raw exchange data, derived research datasets, secrets, machine-specific working files and generated run snapshots are excluded from publication. Published portfolio artifacts contain synthetic predictions and aggregated local-study results. External inputs must be acquired under their own applicable access and redistribution terms.
