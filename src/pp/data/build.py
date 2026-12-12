"""As-of price features with a fixed allow-list and content-hashed artifacts."""

import hashlib
import json
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
from scipy.special import logit

from pp.data.schema import validate_markets, validate_prices
from pp.data.store import safe_component
from pp.scoring import clip_prob

FEATURE_COLUMNS = (
    "market_p",
    "ret_1h",
    "ret_1h_missing",
    "ret_24h",
    "ret_24h_missing",
    "ret_7d",
    "ret_7d_missing",
    "abs_move_24h",
    "rv_7d",
    "n_updates_7d",
    "hours_to_close",
    "age_days",
    "is_weekend",
    "dist_round_10",
    "dist_round_25",
    "price_band",
    "price_age_hours",
    "age_logit",
    "horizon_logit",
    "staleness_logit",
)
METADATA_COLUMNS = (
    "contract_id",
    "source",
    "category",
    "event_id",
    "question",
    "neg_risk",
    "is_mutually_exclusive",
    "group_complete",
    "group_expected_count",
    "is_real_money",
    "snapshot_ts",
    "horizon_h",
    "scheduled_close_ts",
    "resolved_ts",
    "outcome",
)


def select_features(df):
    """Strict selection: never discover numeric columns from a labeled table."""
    return df.loc[:, FEATURE_COLUMNS].copy()


def _asof(left, right, left_on, right_on):
    return pd.merge_asof(
        left.sort_values(left_on),
        right.sort_values(right_on),
        by="contract_id",
        left_on=left_on,
        right_on=right_on,
        direction="backward",
        allow_exact_matches=True,
    )


def build_snapshots(markets, prices, horizons_hours=(24, 72, 168), max_staleness_hours=6):
    validate_markets(markets)
    validate_prices(prices)
    horizons = np.asarray(horizons_hours, dtype=float)
    if (
        horizons.ndim != 1
        or not len(horizons)
        or not np.isfinite(horizons).all()
        or (horizons < 0).any()
        or len(set(horizons)) != len(horizons)
        or not np.isfinite(max_staleness_hours)
        or max_staleness_hours < 0
    ):
        raise ValueError("invalid horizons/staleness")
    # Only explicitly allowed ex-ante metadata enters the build. Flags must be
    # timestamp-audited by the source; missing flags disable book normalization.
    markets = markets.copy()
    for flag in ("neg_risk", "is_mutually_exclusive", "group_complete"):
        if flag not in markets:
            markets[flag] = False
    # Supplied from an audited ex-ante exhaustive book, never inferred from
    # resolved markets or surviving price rows. Missing counts disable F7.
    if "group_expected_count" not in markets:
        markets["group_expected_count"] = np.nan
    m = markets.loc[
        markets.outcome.isin([0, 1]),
        [
            "contract_id",
            "source",
            "category",
            "event_id",
            "question",
            "neg_risk",
            "is_mutually_exclusive",
            "group_complete",
            "group_expected_count",
            "is_real_money",
            "created_ts",
            "scheduled_close_ts",
            "resolved_ts",
            "outcome",
        ],
    ].copy()
    s = m.merge(pd.DataFrame({"horizon_h": horizons}), how="cross")
    s["snapshot_ts"] = s.scheduled_close_ts - pd.to_timedelta(s.horizon_h, unit="h")
    s = s[
        (s.snapshot_ts > s.created_ts) & (s.resolved_ts.isna() | (s.resolved_ts > s.snapshot_ts))
    ].copy()
    if s.empty or prices.empty:
        return pd.DataFrame(columns=(*METADATA_COLUMNS, *FEATURE_COLUMNS))
    p = prices.loc[:, ["contract_id", "ts", "price_yes"]].copy()
    p["z"] = logit(clip_prob(p.price_yes))
    p = p.sort_values(["contract_id", "ts"])
    # Count observed updates in (t-7d, t], then subtract prefix counts as-of left edge.
    p["count"] = p.groupby("contract_id").cumcount() + 1
    s = _asof(s, p, "snapshot_ts", "ts")
    s = s[s.ts.notna() & ((s.snapshot_ts - s.ts) <= pd.Timedelta(hours=max_staleness_hours))].copy()
    if s.empty:
        return pd.DataFrame(columns=(*METADATA_COLUMNS, *FEATURE_COLUMNS))
    # Equivalent to devig_binary(price, no_price=None), vectorized for a lone YES series.
    s["market_p"] = clip_prob(s.price_yes)
    for hours, name in ((1, "ret_1h"), (24, "ret_24h"), (168, "ret_7d")):
        s["lag_ts"] = s.snapshot_ts - pd.Timedelta(hours=hours)
        lag = p[["contract_id", "ts", "z"]].rename(columns={"ts": "prior_ts", "z": "prior_z"})
        s = _asof(s, lag, "lag_ts", "prior_ts")
        missing = s.prior_ts.isna() | (s.prior_ts < s.created_ts)
        s[name] = (s.z - s.prior_z).where(~missing, 0.0)
        s[name + "_missing"] = missing
        s = s.drop(columns=["prior_ts", "prior_z"])
    s["abs_move_24h"] = s.ret_24h.abs()
    count = p[["contract_id", "ts", "count"]].rename(
        columns={"ts": "count_ts", "count": "prior_count"}
    )
    s = _asof(s, count, "lag_ts", "count_ts")
    s["n_updates_7d"] = (s["count"] - s.prior_count.fillna(0)).astype(int)
    # Right-labeled hourly bins use only updates at/before their label. Forward
    # filling never borrows a future update. A partial current hour is not used.
    hourly = []
    snapshot_ends = s.groupby("contract_id").snapshot_ts.max().dt.floor("h")
    for cid, group in p.groupby("contract_id", sort=True):
        if cid not in snapshot_ends:
            continue
        z = group.set_index("ts").z.resample("1h", closed="right", label="right").last().ffill()
        # Include trailing flat hours even when no future observation extends the
        # resampler. Future-price presence must not determine past volatility bins.
        end = max(z.index.max(), snapshot_ends.loc[cid])
        z = z.reindex(pd.date_range(z.index.min(), end, freq="h")).ffill()
        rv = z.diff().rolling(168, min_periods=2).std().fillna(0)
        hourly.append(pd.DataFrame({"contract_id": cid, "hour_ts": rv.index, "rv_7d": rv.values}))
    s = _asof(s, pd.concat(hourly, ignore_index=True), "snapshot_ts", "hour_ts")
    s["rv_7d"] = s.rv_7d.fillna(0)
    s["hours_to_close"] = s.horizon_h
    s["age_days"] = (s.snapshot_ts - s.created_ts).dt.total_seconds() / 86400
    s["is_weekend"] = s.snapshot_ts.dt.day_of_week >= 5
    s["dist_round_10"] = abs(s.market_p - (s.market_p / 0.1).round() * 0.1)
    s["dist_round_25"] = abs(s.market_p - (s.market_p / 0.25).round() * 0.25)
    s["price_age_hours"] = (s.snapshot_ts - s.ts).dt.total_seconds() / 3600
    z = logit(s.market_p)
    s["age_logit"] = z * np.log1p(s.age_days)
    s["horizon_logit"] = z * abs(z) * np.log1p(s.hours_to_close)
    s["staleness_logit"] = z * np.log1p(s.price_age_hours)
    s["price_band"] = np.minimum((s.market_p * 10).astype(int), 9)
    return (
        s.loc[:, (*METADATA_COLUMNS, *FEATURE_COLUMNS)]
        .sort_values(["contract_id", "snapshot_ts", "horizon_h"])
        .reset_index(drop=True)
    )


def write_derived(
    df,
    name,
    input_raw_sha256=(),
    root="data/derived",
    manifest_root="reports/manifests",
    build_params=None,
):
    name = safe_component(name)
    root, manifest_root = Path(root), Path(manifest_root)
    root.mkdir(parents=True, exist_ok=True)
    manifest_root.mkdir(parents=True, exist_ok=True)
    path = root / f"{name}.parquet"
    # Canonical row/column ordering is the caller's responsibility; no volatile
    # pandas attrs or dataframe index enter the parquet bytes.
    clean = df.copy()
    clean.attrs = {}
    clean.to_parquet(path, index=False, engine="pyarrow", compression="snappy")
    try:
        commit = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True, stderr=subprocess.DEVNULL
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        commit = None
    entry = {
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "row_count": len(df),
        "input_raw_sha256": sorted(set(input_raw_sha256)),
        "git_commit": commit,
        "built_at": pd.Timestamp.now(tz="UTC").isoformat(),
        "build_params": build_params or {},
        "pandas_version": pd.__version__,
        "pyarrow_version": pa.__version__,
    }
    manifest_path = root / "MANIFEST.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    manifest[name] = entry
    manifest_path.write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n")
    (manifest_root / f"{name}.json").write_text(json.dumps(entry, sort_keys=True, indent=2) + "\n")
    return entry
