"""Seeded hourly paths. Generated data is not evidence of market outperformance."""

import numpy as np
import pandas as pd
from scipy.special import expit, logit

from pp.data.schema import market_frame, price_frame


def make_synthetic(
    n_contracts=2000,
    seed=0,
    flb_slope=0.7,
    noise=0.3,
    n_categories=4,
    start="2024-01-01",
    months=24,
):
    if n_contracts < 0 or n_categories < 1 or months < 1 or noise < 0:
        raise ValueError("invalid synthetic dimensions/noise")
    rng = np.random.default_rng(seed)
    start = pd.Timestamp(start)
    start = start.tz_localize("UTC") if start.tzinfo is None else start.tz_convert("UTC")
    end = start + pd.DateOffset(months=months)
    total_hours = int((end - start).total_seconds() // 3600)
    markets, price_parts = [], []
    for i in range(n_contracts):
        lifetime = int(rng.integers(48, min(24 * 21, total_hours)))
        created = start + pd.Timedelta(hours=int(rng.integers(0, total_hours - lifetime)))
        close = created + pd.Timedelta(hours=lifetime)
        initial = expit(rng.normal(0, 1.2))
        # General paths follow a Gaussian random walk in latent logit space.
        # With a terminal Bernoulli label, a nonconstant logit random walk is
        # not an efficient probability forecast (Jensen's inequality). Use the
        # constant-path null explicitly when requesting efficient markets.
        logits = logit(initial) + np.cumsum(rng.normal(0, 0.04, lifetime + 1))
        if flb_slope == 1.0 and noise == 0:
            logits[:] = logit(initial)
        probabilities = expit(logits)
        p = expit(flb_slope * logit(probabilities) + noise * rng.normal(size=lifetime + 1))
        cid = f"synthetic:{i}"
        markets.append(
            {
                "contract_id": cid,
                "source": "synthetic",
                "question": f"Synthetic question {i}?",
                "category": f"category_{rng.integers(n_categories)}",
                "event_id": f"event_{i // 3}",
                "created_ts": created,
                "scheduled_close_ts": close,
                "resolved_ts": close + pd.Timedelta(minutes=int(rng.integers(1, 181))),
                "outcome": float(rng.binomial(1, probabilities[-1])),
                "rules_text": "Synthetic Bernoulli",
                "url": "",
                "is_real_money": False,
            }
        )
        price_parts.append(
            pd.DataFrame(
                {
                    "contract_id": cid,
                    "ts": pd.date_range(created, close, freq="h"),
                    "price_yes": p,
                }
            )
        )
    prices = pd.concat(price_parts, ignore_index=True) if price_parts else price_frame([])
    return market_frame(markets), prices
