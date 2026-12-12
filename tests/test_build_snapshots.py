import numpy as np
import pandas as pd
from pandas.testing import assert_frame_equal

from pp.data.build import (
    FEATURE_COLUMNS,
    METADATA_COLUMNS,
    build_snapshots,
    select_features,
    write_derived,
)
from pp.data.schema import market_frame, price_frame
from pp.data.synthetic import make_synthetic


def example():
    m = market_frame(
        [
            {
                "contract_id": "fixture:1",
                "source": "fixture",
                "question": "Synthetic?",
                "category": "test",
                "event_id": None,
                "created_ts": "2024-01-01T00:00:00Z",
                "scheduled_close_ts": "2024-01-10T00:00:00Z",
                "resolved_ts": "2024-01-10T01:00:00Z",
                "outcome": 1.0,
                "rules_text": "",
                "url": "",
                "is_real_money": False,
            }
        ]
    )
    ts = pd.date_range("2024-01-01", "2024-01-10", freq="h", tz="UTC")
    p = price_frame([(m.contract_id.iloc[0], t, 0.3 + i / 1000) for i, t in enumerate(ts)])
    return m, p


def test_future_price_cannot_change_any_feature():
    m, p = example()
    before = build_snapshots(m, p, [24])
    cutoff = before.snapshot_ts.iloc[0]
    altered = p.copy()
    altered.loc[altered.ts > cutoff, "price_yes"] = 0.99
    altered = pd.concat(
        [altered, price_frame([("fixture:1", cutoff + pd.Timedelta(seconds=1), 0.01)])]
    )
    after = build_snapshots(m, altered, [24])
    assert_frame_equal(before, after)
    # Same result even with every later price deleted (including future hourly bins).
    assert_frame_equal(before, build_snapshots(m, p[p.ts <= cutoff], [24]))


def test_stale_and_resolved_and_creation():
    m, p = example()
    cutoff = pd.Timestamp("2024-01-09", tz="UTC")
    assert build_snapshots(
        m, p[p.ts < cutoff - pd.Timedelta(hours=2)], [24], max_staleness_hours=2
    ).empty
    m.loc[0, "resolved_ts"] = cutoff
    assert build_snapshots(m, p, [24]).empty
    m.loc[0, "resolved_ts"] = pd.NaT
    assert len(build_snapshots(m, p, [24])) == 1
    assert build_snapshots(m, p, [216]).empty


def test_feature_allow_list_and_labels_do_not_feed_features():
    expected = {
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
    }
    assert set(FEATURE_COLUMNS) == expected
    m, p = example()
    before = build_snapshots(m, p, [24])
    m["post_volume"], m["post_liquidity"] = float("inf"), 1e100
    m["outcome"] = 0.0
    m["resolved_ts"] = m.resolved_ts + pd.Timedelta(days=10)
    after = build_snapshots(m, p, [24])
    assert set(after) == set(METADATA_COLUMNS) | expected
    assert_frame_equal(select_features(before), select_features(after))
    assert before.ret_1h.iloc[0] > 0
    assert before.n_updates_7d.iloc[0] == 168
    assert not before.ret_7d_missing.iloc[0]


def test_missing_flags_and_multi_contract():
    m, p = make_synthetic(10)
    s = build_snapshots(m, p)
    assert len(s) > 10
    assert (s.loc[s.ret_7d_missing, "ret_7d"] == 0).all()
    assert s.rv_7d.ge(0).all()
    assert s.price_band.between(0, 9).all()


def test_hash_determinism(tmp_path):
    results = []
    for i in range(2):
        m, p = make_synthetic(20, seed=42)
        s = build_snapshots(m, p)
        entries = [
            write_derived(frame, name, root=tmp_path / str(i), manifest_root=tmp_path / "manifests")
            for name, frame in [("markets", m), ("prices", p), ("snapshots", s)]
        ]
        results.append([e["sha256"] for e in entries])
    assert results[0] == results[1]


def test_cli_build_uses_snapshot_config(tmp_path, monkeypatch):
    import json

    from pp.cli import main

    snapshot_params = {"horizons_hours": [12, 48], "max_staleness_hours": 0.5}
    monkeypatch.setattr("pp.config.load_config", lambda: {"snapshots": snapshot_params})
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["pp", "build", "--synthetic", "--n-contracts", "10"])

    assert main() == 0
    markets = pd.read_parquet("data/derived/markets.parquet")
    prices = pd.read_parquet("data/derived/prices.parquet")
    snapshots = pd.read_parquet("data/derived/snapshots.parquet")
    assert not snapshots.empty
    assert_frame_equal(snapshots, build_snapshots(markets, prices, **snapshot_params))
    for name in ("markets", "prices", "snapshots"):
        manifest = json.loads((tmp_path / "reports/manifests" / f"{name}.json").read_text())
        assert {key: manifest["build_params"][key] for key in snapshot_params} == snapshot_params


def test_efficient_mode_constant_calibrated_paths():
    m, p = make_synthetic(100, flb_slope=1, noise=0)
    assert p.groupby("contract_id").price_yes.nunique().eq(1).all()
    assert np.isfinite(p.price_yes).all()
    assert m.outcome.isin([0, 1]).all()


def test_returns_and_volatility_match_hand_computation():
    from scipy.special import logit

    m, p = example()
    result = build_snapshots(m, p, [24]).iloc[0]
    cutoff = result.snapshot_ts
    z = p.set_index("ts").price_yes.map(logit)
    for hours, col in [(1, "ret_1h"), (24, "ret_24h"), (168, "ret_7d")]:
        expected = z.loc[cutoff] - z.loc[cutoff - pd.Timedelta(hours=hours)]
        np.testing.assert_allclose(result[col], expected)
    expected_rv = z.diff().loc[cutoff - pd.Timedelta(hours=167) : cutoff].std()
    np.testing.assert_allclose(result.rv_7d, expected_rv)
    np.testing.assert_allclose(result.abs_move_24h, abs(result.ret_24h))


def test_age_horizon_and_staleness_interactions_are_ex_ante():
    from scipy.special import logit

    markets, prices = example()
    cutoff = pd.Timestamp("2024-01-09", tz="UTC")
    # Last quote is two hours old; later data must not change quote age/features.
    prices = prices.loc[(prices.ts <= cutoff - pd.Timedelta(hours=2)) | (prices.ts > cutoff)]
    row = build_snapshots(markets, prices, [24]).iloc[0]
    z = logit(row.market_p)
    assert row.price_age_hours == 2
    assert row.age_days == 8
    np.testing.assert_allclose(row.age_logit, z * np.log1p(8))
    np.testing.assert_allclose(row.horizon_logit, z * abs(z) * np.log1p(24))
    np.testing.assert_allclose(row.staleness_logit, z * np.log1p(2))
    assert_frame_equal(build_snapshots(markets, prices, [24]),
                       build_snapshots(markets, prices.loc[prices.ts <= cutoff], [24]))
