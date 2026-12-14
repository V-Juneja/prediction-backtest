# External adapter and data limitations

| item | what is needed | why | workaround |
| --- | --- | --- | --- |
| Polymarket data collection | Separate permission/license consistent with current terms | Terms prohibit automated extraction despite public API docs | Parser on synthetic fixtures only; fetch refuses |
| Live Manifold smoke fetch | Working API DNS and a successful robots check | DNS/robots access failed during the original adapter review | Offline fixtures and synthetic build |
| Live metadata verification | Permitted raw responses | Polymarket prohibited; Manifold unreachable | Explicitly document provisional mappings and metadata revision risk |
| Kalshi data completeness and point-in-time provenance | Complete historical pages and independently verifiable decision-time contract metadata | User confirmed written permission; the bounded collected sample is truncated and archive close times may be ex-post | Use locally stored raw samples for labeled exploratory checks only |
| F2 and three-way comparison | JEV_API_KEY + pinned JEV_MODEL_VERSION + PP_BUDGET_USD>0, plus clarification/permission for this project's scope under TypeSafe MCA 2.3(b) | Official docs found, but similar/competing-service restrictions affect the planned Jev-like model; live transport disabled | Offline injectable mock tests and free immutable replay |
| F3 execution / uncontaminated claims | Optional [local] environment and verified cutoff evidence (or a justified conservative bound) | Optional dependencies and an exact model cutoff are not part of the default setup | Offline fake-model calibration/leakage checks; unknown cutoff flags all rows |
| F4 historical use | Licensed timestamped sports-analysis forecast export via PP_NBA_PREDICTIONS | Read access exists, but saved retrospective forecasts lack as-of availability; underlying data rights unresolved | Tested read-only export bridge; matched NBA rows raise ForecasterUnavailable without provenance |
