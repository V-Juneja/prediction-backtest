"""Cash-funded paper simulation; acquisition prices include all configured costs."""

from dataclasses import dataclass
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd

from pp.aec import AdaptiveEdgeControl
from pp.clustering import apply_cluster_caps
from pp.sizing import CostModel, Position, pnl, size_position

TRADE_COLUMNS = ["placed_at", "contract_id", "side", "stake", "cost", "p", "market_p",
                 "aec_mult", "cluster_id", "resolved_at", "outcome", "pnl"]


@dataclass
class BacktestResult:
    trades: pd.DataFrame
    equity_curve: pd.DataFrame
    total_pnl: float
    roi_on_staked: float
    max_drawdown: float
    n_bets: int
    monthly_pnl: pd.DataFrame
    fraction_of_positive_months: float
    aec_history: pd.DataFrame
    skipped_non_real_money: int

    @property
    def roi(self):
        return self.roi_on_staked


def max_drawdown(equity):
    """Maximum peak-to-trough decline in dollars, including initial equity."""
    values = np.asarray(equity, dtype=float)
    if values.ndim != 1 or not np.isfinite(values).all():
        raise ValueError("equity must be a finite vector")
    return float(np.max(np.maximum.accumulate(values) - values)) if values.size else 0.0


def run_backtest(preds, cfg, use_aec=True, use_clusters=True, use_shrinkage=True, horizon_h=24):
    """Simulate one purchase per contract at one horizon, without borrowed cash.

    Equity carries unresolved purchases at acquisition cost (no invented marks).
    Cluster limits reserve existing stakes; they never resize a previously placed
    bet. AEC observes aggregate unscaled shadow returns only at resolution, even
    when its multiplier is zero, so a disabled strategy can recover.
    """
    costs, sizing = cfg["costs"], cfg["sizing"]
    cost = CostModel(**{k: costs[k] for k in ("fee_rate", "half_spread", "slippage")})
    limit = float(costs["max_stake_usd"])
    initial = float(sizing["bankroll"])
    if not np.isfinite(limit) or limit < 0 or not np.isfinite(initial) or initial <= 0:
        raise ValueError("need finite nonnegative liquidity cap and positive bankroll")
    cap = float(sizing["cluster_cap"])
    if not np.isfinite(cap) or not 0 <= cap <= 1:
        raise ValueError("cluster_cap must be in [0, 1]")
    required = {"contract_id", "snapshot_ts", "horizon_h", "p", "p_se", "market_p",
                "outcome", "resolved_ts", "cluster_id", "is_real_money"}
    if not required <= set(preds):
        raise ValueError(f"missing columns: {sorted(required - set(preds))}")
    frame = preds.loc[preds.horizon_h == horizon_h].copy()
    if not frame.is_real_money.isin([True, False]).all():
        raise ValueError("is_real_money must be boolean")
    eligible = frame.is_real_money.astype(bool)
    if "source" in frame:
        eligible &= ~frame.source.eq("manifold")
    skipped = int((~eligible).sum())
    frame = frame.loc[eligible].copy()
    for column in ("snapshot_ts", "resolved_ts"):
        frame[column] = pd.to_datetime(frame[column], utc=True, errors="raise")
    if (frame[["snapshot_ts", "resolved_ts", "contract_id", "cluster_id"]].isna().any().any()
            or (frame.resolved_ts <= frame.snapshot_ts).any()
            or not frame.outcome.isin([0, 1]).all()):
        raise ValueError("need non-null IDs/times, binary outcomes and resolution after placement")
    for column in ("p", "market_p", "p_se"):
        values = frame[column].to_numpy(dtype=float)
        if (not np.isfinite(values).all() or (values < 0).any()
                or (column != "p_se" and (values > 1).any())):
            raise ValueError(f"invalid {column}")
    frame = frame.sort_values(["snapshot_ts", "contract_id"], kind="stable")
    # Repeated snapshots cannot establish multiple positions in the same contract.
    frame = frame.drop_duplicates("contract_id", keep="first")
    controller = AdaptiveEdgeControl()
    cash = initial
    opened, trades, aec_rows = [], [], []
    start = frame.snapshot_ts.min() if len(frame) else pd.NaT
    equity = [{"resolved_at": start, "equity": initial}]

    def settle(now):
        nonlocal cash, opened
        due = sorted({item["resolved_at"] for item in opened if item["resolved_at"] <= now})
        for timestamp in due:
            resolved = [item for item in opened if item["resolved_at"] == timestamp]
            for item in resolved:
                position = Position(item["side"], item["stake"], 0.0, 0.0, item["cost"])
                item["pnl"] = pnl(position, item["outcome"])
                shadow = Position(item["side"], item["shadow_stake"], 0.0, 0.0, item["cost"])
                item["shadow_pnl"] = pnl(shadow, item["outcome"])
                cash += item["stake"] + item["pnl"]
            shadow_stake = sum(item["shadow_stake"] for item in resolved)
            shadow_pnl = sum(item["shadow_pnl"] for item in resolved)
            if use_aec and shadow_stake > 0:
                signal = shadow_pnl / shadow_stake
                controller.update(signal, gross=1.0)
                aec_rows.append({"resolved_at": timestamp, "signal": signal,
                                 "shadow_stake": shadow_stake,
                                 "multiplier": controller.multiplier()})
            opened = [item for item in opened if item["resolved_at"] != timestamp]
            equity.append({"resolved_at": timestamp,
                           "equity": cash + sum(item["stake"] for item in opened)})

    for now, group in frame.groupby("snapshot_ts", sort=True):
        settle(now)
        bankroll = cash + sum(item["stake"] for item in opened)
        multiplier = controller.multiplier() if use_aec else 1.0
        candidates = []
        for row in group.itertuples(index=False):
            position = size_position(
                row.p, row.market_p, bankroll, cost=cost,
                kelly_fraction=sizing["kelly_fraction"],
                per_contract_cap=sizing["per_contract_cap"],
                min_net_edge=sizing["min_net_edge"],
                prob_se=row.p_se if use_shrinkage else 0.0, max_stake_usd=limit)
            if position.stake > 0:
                candidates.append((row, position))
        if not candidates:
            continue
        stakes = pd.Series({row.contract_id: pos.stake * multiplier for row, pos in candidates})
        clusters = pd.Series({row.contract_id: row.cluster_id for row, _ in candidates})
        if use_clusters:
            # Cap the combined book, then allocate only the remaining capacity.
            # Existing contracts are immutable, so proportional rescaling of the
            # combined book alone would incorrectly free capacity for new orders.
            old = pd.Series({item["contract_id"]: item["stake"] for item in opened}, dtype=float)
            old_clusters = pd.Series({item["contract_id"]: item["cluster_id"] for item in opened},
                                     dtype=object)
            capped = apply_cluster_caps(pd.concat([old, stakes]),
                                        pd.concat([old_clusters, clusters]), bankroll, cap)
            for cluster in clusters.unique():
                ids = clusters.index[clusters == cluster]
                used = old.loc[old_clusters == cluster].sum()
                remaining = max(0.0, cap * bankroll - used)
                total = stakes.loc[ids].sum()
                # Use apply_cluster_caps for new-only groups; reserve old exposure otherwise.
                if used == 0:
                    stakes.loc[ids] = capped.loc[ids]
                elif total > 0:
                    stakes.loc[ids] *= min(1.0, remaining / total)
        if stakes.sum() > cash:
            stakes *= max(0.0, cash) / stakes.sum()
        for row, position in candidates:
            stake = float(stakes.loc[row.contract_id])
            actual = Position(position.side, stake, position.net_edge,
                              position.kelly_raw, position.cost)
            trade = {"placed_at": now, "contract_id": row.contract_id, "side": actual.side,
                     "stake": stake, "cost": actual.cost, "p": row.p, "market_p": row.market_p,
                     "aec_mult": multiplier, "cluster_id": row.cluster_id,
                     "resolved_at": row.resolved_ts, "outcome": int(row.outcome)}
            # No realized return is computed until settle() reaches resolved_at.
            trade["shadow_stake"] = position.stake
            opened.append(trade)
            cash -= stake
            if stake > 0:
                trades.append(trade)
    if opened:
        settle(max(item["resolved_at"] for item in opened))
    trade_frame = pd.DataFrame(trades, columns=TRADE_COLUMNS)
    equity_frame = pd.DataFrame(equity)
    total_pnl = float(trade_frame.pnl.sum())
    total_staked = float(trade_frame.stake.sum())
    monthly = pd.DataFrame(columns=["month", "pnl"])
    if len(frame):
        months = pd.period_range(start.tz_localize(None).to_period("M"),
                                 frame.resolved_ts.max().tz_localize(None).to_period("M"), freq="M")
        totals = pd.Series(0.0, index=months)
        if len(trade_frame):
            labels = trade_frame.resolved_at.dt.tz_localize(None).dt.to_period("M")
            totals = trade_frame.pnl.groupby(labels).sum().reindex(months, fill_value=0.0)
        monthly = totals.rename_axis("month").rename("pnl").reset_index()
        monthly["month"] = monthly.month.astype(str)
    return BacktestResult(
        trade_frame, equity_frame, total_pnl, total_pnl / total_staked if total_staked else 0.0,
        max_drawdown(equity_frame.equity), len(trades), monthly,
        float((monthly.pnl > 0).mean()) if len(monthly) else 0.0,
        pd.DataFrame(aec_rows, columns=["resolved_at", "signal", "shadow_stake", "multiplier"]),
        skipped)


def write_paper_log(result, path):
    """Write a simulation CSV with an explicit UTC run timestamp comment."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as stream:
        stream.write(f"# paper simulation run_timestamp={pd.Timestamp.now(tz='UTC').isoformat()}\n")
        result.trades.to_csv(stream, index=False)


def cost_sensitivity(preds, cfg, multipliers=(0.5, 1.0, 2.0), **kwargs):
    """Rerun all fee × spread × slippage multiples (27 default scenarios)."""
    multipliers = tuple(multipliers)
    if not multipliers or any(not np.isfinite(m) or m <= 0 for m in multipliers):
        raise ValueError("cost multipliers must be positive and finite")
    keys = ("fee_rate", "half_spread", "slippage")
    rows = []
    for levels in product(multipliers, repeat=3):
        varied = {**cfg, "costs": dict(cfg["costs"])}
        for key, multiplier in zip(keys, levels):
            varied["costs"][key] *= multiplier
        result = run_backtest(preds, varied, **kwargs)
        rows.append({**{f"{key}_multiplier": level for key, level in zip(keys, levels)},
                     "total_pnl": result.total_pnl,
                     "roi_on_staked": result.roi_on_staked, "n_bets": result.n_bets})
    return pd.DataFrame(rows)
