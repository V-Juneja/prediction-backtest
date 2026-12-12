"""Canonical schemas. Validators reject rather than silently repair inputs."""

import numpy as np
import pandas as pd

MARKET_COLUMNS = (
    "contract_id",
    "source",
    "question",
    "category",
    "event_id",
    "created_ts",
    "scheduled_close_ts",
    "resolved_ts",
    "outcome",
    "rules_text",
    "url",
    "is_real_money",
)
PRICE_COLUMNS = ("contract_id", "ts", "price_yes")
TIMESTAMP_COLUMNS = ("created_ts", "scheduled_close_ts", "resolved_ts")


def _required(df, columns):
    missing = set(columns) - set(df.columns)
    if missing:
        raise ValueError(f"missing columns: {sorted(missing)}")


def _utc(series, nullable=False):
    if not isinstance(series.dtype, pd.DatetimeTZDtype) or str(series.dt.tz) != "UTC":
        raise ValueError(f"{series.name} must be timezone-aware UTC")
    if not nullable and series.isna().any():
        raise ValueError(f"{series.name} may not be null")


def _ids(series):
    if not series.map(
        lambda x: (
            isinstance(x, str)
            and bool(x.split(":", 1)[-1])
            and ":" in x
            and bool(x.split(":", 1)[0])
        )
    ).all():
        raise ValueError("contract_id must be a source:id string")


def validate_markets(df: pd.DataFrame) -> None:
    _required(df, MARKET_COLUMNS)
    _ids(df.contract_id)
    if df.contract_id.duplicated().any():
        raise ValueError("duplicate market keys")
    for col in TIMESTAMP_COLUMNS:
        _utc(df[col], nullable=col == "resolved_ts")
    for col in ("source", "question", "category", "rules_text", "url"):
        if not df[col].map(lambda x: isinstance(x, str)).all():
            raise ValueError(f"{col} must contain strings")
    if not df.event_id.map(lambda x: pd.isna(x) or isinstance(x, str)).all():
        raise ValueError("event_id must be nullable strings")
    if not (df.contract_id.str.split(":", n=1).str[0] == df.source).all():
        raise ValueError("contract source mismatch")
    if not pd.api.types.is_bool_dtype(df.is_real_money) or df.is_real_money.isna().any():
        raise ValueError("is_real_money must be boolean")
    if (
        not pd.api.types.is_numeric_dtype(df.outcome)
        or not (df.outcome.isna() | df.outcome.isin([0, 1])).all()
    ):
        raise ValueError("outcome must be 0, 1 or NaN")
    if (df.created_ts > df.scheduled_close_ts).any():
        raise ValueError("created_ts exceeds scheduled_close_ts")


def validate_prices(df: pd.DataFrame) -> None:
    _required(df, PRICE_COLUMNS)
    _ids(df.contract_id)
    _utc(df.ts)
    if df.duplicated(["contract_id", "ts"]).any():
        raise ValueError("duplicate price keys")
    if (
        not pd.api.types.is_numeric_dtype(df.price_yes)
        or not (np.isfinite(df.price_yes) & df.price_yes.between(0, 1)).all()
    ):
        raise ValueError("price_yes must be finite and in [0, 1]")


def market_frame(rows) -> pd.DataFrame:
    """Normalize parsed rows, preserving diagnostic post_ columns."""
    df = pd.DataFrame(rows) if rows else pd.DataFrame(columns=MARKET_COLUMNS)
    for col in TIMESTAMP_COLUMNS:
        df[col] = pd.to_datetime(df[col], utc=True)
    df["outcome"] = df.outcome.astype(float)
    df["is_real_money"] = df.is_real_money.astype(bool)
    validate_markets(df)
    return df


def price_frame(rows) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=PRICE_COLUMNS)
    df["ts"] = pd.to_datetime(df.ts, utc=True)
    df["price_yes"] = df.price_yes.astype(float)
    df = df.drop_duplicates(["contract_id", "ts"], keep="last")
    df = df.sort_values(["contract_id", "ts"]).reset_index(drop=True)
    validate_prices(df)
    return df
