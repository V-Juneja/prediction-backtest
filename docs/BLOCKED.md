# Blockers

| item | what is needed | why | workaround |
| --- | --- | --- | --- |
| Polymarket data collection | Separate permission/license consistent with current terms | Terms prohibit automated extraction despite public API docs | Parser on synthetic fixtures only; fetch refuses |
| Live Manifold smoke fetch | Working API DNS and a successful robots check | Local DNS fails; robots permission unknown | Offline fixtures and synthetic build |
| Live metadata verification | Permitted raw responses | Polymarket prohibited; Manifold unreachable | Explicitly document provisional mappings and metadata revision risk |
| Kalshi data completeness and point-in-time provenance | Complete historical pages and independently verifiable decision-time contract metadata | User confirmed written permission; the bounded collected sample is truncated and archive close times may be ex-post | Use locally stored raw samples for labeled exploratory checks only |
| F2 and three-way comparison | JEV_API_KEY + pinned JEV_MODEL_VERSION + PP_BUDGET_USD>0, plus clarification/permission for this project's scope under TypeSafe MCA 2.3(b) | Official docs found, but similar/competing-service restrictions affect the planned Jev-like model; live transport disabled | Offline injectable mock tests and free immutable replay |
| F3 execution / uncontaminated claims | Optional [local] environment and verified cutoff evidence (or a justified conservative bound) | No torch/transformers installed; exact cutoff not published in Qwen card | Offline fake-model calibration/leakage checks; unknown cutoff flags all rows |
| F4 historical use | Licensed timestamped sports-analysis forecast export via PP_NBA_PREDICTIONS | Read access exists, but saved retrospective forecasts lack as-of availability; underlying data rights unresolved | Tested read-only export bridge; matched NBA rows raise ForecasterUnavailable without provenance |
| Read-only .git | A writable git metadata directory, or the user commits the working tree themselves | Session permissions prohibit creating .git/index.lock; implementation remains uncommitted | Keep reviewable working-tree files; no push or git-metadata writes |
| Clean-copy reproduction execution | Package-index network/DNS access or a complete permitted offline wheelhouse | Setup in the clean copy cannot install setuptools/dependencies | Independent verification passes locally; successful clean-copy rerun remains unverified |
