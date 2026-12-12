# Kalshi full archive

Latest verified compact coverage: 4,390,400 unique non-combo contracts across 4,421 pages (historical page 4200). Full raw-page SHA and pointer checks passed with zero failures. Both traversals remain incomplete. Compressed raw bytes: 196,798,274; reported SQLite footprint at collection: 1,618,653,232 bytes. This is description coverage, not executable historical price coverage.

Run `.venv/bin/python scripts/kalshi_full_archive.py` from this project to resume catalog collection. `--max-pages N` bounds each endpoint per invocation; zero exhausts cursors. `--report-only` rebuilds coverage without network access.

Storage: immutable compressed response bytes and SHA-256 provenance sidecars in `data/raw/kalshi_full/`; transactional SQLite catalog and cursor checkpoints in `data/kalshi_full/catalog.sqlite`. API categories come from series definitions; unmatched series remain Unclassified. Combination contracts can be labeled Exotics. Coverage is reported in `reports/kalshi/full_archive_coverage.json`. Failures persist in SQLite. Catalog refreshes need a new generation/checkpoint reset; a completed traversal is a point-in-time capture, not continuous synchronization.

The existing forecasting harness builds as-of features, trains only on labels resolved before each fold, and runs chronological development experiments. It keeps a separate locked holdout. Its portfolio simulator reserves cash for open positions and charges modeled fees, spreads, and slippage. None of those safeguards makes candle quotes executable.

Integration status: catalog is available for enumeration and source/category joins. Full price-history ingestion and a point-in-time metadata adapter are still required before full-universe harness experiments. Do not fabricate scheduled historical close times from revised settled metadata or overwrite the existing synthetic dataset. Historical depth, deleted contracts, and exchange completeness cannot be guaranteed by cursor exhaustion.


## Additional bounded archive tranche

Historical traversal advanced from page 1700 to page 2200 with 500,000 additional unique non-combo descriptions. The compact catalog now contains 2,390,400 unique contracts, with 2,421 current/historical pages in total. Both traversals remain incomplete; this is not every contract ever listed and does not represent price-history coverage. Raw compressed bytes total 106,856,492; the reported SQLite index footprint is 869,244,656 bytes. Unique old full-store data remains untouched. Full pointer/hash verification is recorded separately in `reports/kalshi/compact_catalog_integrity.json`.


## Second additional bounded tranche

Historical traversal now reaches page 2700 after another 500,000 unique descriptions. Current compact total: 2,890,400 unique non-combo contracts and 2,921 indexed pages. Full immutable-byte hash and pointer alignment verification passed with zero failures for all 2,890,400 contracts. Both current and historical traversals remain incomplete; descriptions are not candle/order-book coverage. Compressed raw bytes: 130,246,420; index footprint at collection completion: 1,055,692,448 bytes.


## Historical traversal through page 3200

A third additional 500-page tranche adds 500,000 unique non-combo descriptions. Current total: 3,390,400 contracts across 3,421 indexed pages. Every current contract pointer and raw-page SHA passes full verification with zero failures. Current and historical traversals are both incomplete. Raw compressed footprint: 152,778,457 bytes; SQLite footprint at collection completion: 1,238,033,888 bytes. The preserved old store remains untouched, and descriptions are distinct from historical executable-price coverage.
