# Data storage

`raw/` is immutable: retain original bytes, fetch timestamps, and source terms.
`derived/` is rebuilt by `pp build` with content hashes. `cache/` holds
reproducibility caches. Storage contents are ignored by git; only this README
is included in the portable repository inventory. Package code in `src/pp/data/`
is included independently of this storage directory.
