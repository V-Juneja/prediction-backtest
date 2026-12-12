import numpy as np
import pandas as pd
import pytest

from pp.data.build import build_snapshots
from pp.data.schema import market_frame, price_frame
from pp.forecasters.f7_consistency import ConsistencyForecaster, ConsistencyLogitForecaster
from pp.harness.asof import AsOfView


def group(probabilities, questions=None, **flags):
    n = len(probabilities)
    return pd.DataFrame({
        "contract_id": [f"fixture:{i}" for i in range(n)],
        "event_id": "event",
        "snapshot_ts": pd.Timestamp("2024-01-01T00:00:00Z"),
        "market_p": probabilities,
        "question": questions or [f"Outcome {i}?" for i in range(n)],
        **flags,
    }, index=np.arange(n) * 3 + 5)


def test_ladder_projection_and_features():
    frame = group([0.6, 0.7, 0.3], [f"Will X be above ${k}k?" for k in [10, 20, 30]])
    model = ConsistencyForecaster()
    np.testing.assert_allclose(model.predict(frame), [0.65, 0.65, 0.3])
    features = model.incoherence_features(frame)
    assert features.index.equals(frame.index)
    np.testing.assert_allclose(features.adj_minus_market, [0.05, -0.05, 0])
    np.testing.assert_allclose(features.incoherence_abs, [0.05, 0.05, 0])
    shuffled = frame.sample(frac=1, random_state=0)
    np.testing.assert_allclose(model.predict(shuffled), pd.Series(
        model.predict(frame), index=frame.index).loc[shuffled.index])


def test_complements_require_ex_ante_complete_book():
    frame = group([0.6, 0.6], neg_risk=True, group_complete=True, group_expected_count=2)
    model = ConsistencyForecaster()
    np.testing.assert_allclose(model.predict(frame), [0.5, 0.5])
    np.testing.assert_allclose(model.incoherence_features(frame).incoherence_abs, 0.2)
    for column in ["neg_risk", "group_complete", "group_expected_count", "contract_id"]:
        missing = frame.drop(columns=column)
        np.testing.assert_allclose(model.predict(missing), frame.market_p)
    frame["neg_risk"] = "False"
    np.testing.assert_allclose(model.predict(frame), frame.market_p)


def test_no_group_passthrough():
    frame = group([0.6, 0.7, 0.3])
    model = ConsistencyForecaster()
    np.testing.assert_array_equal(model.predict(frame), frame.market_p)
    frame["event_id"] = None
    np.testing.assert_array_equal(model.predict(frame), frame.market_p)


def test_calendar_spread():
    frame = group([0.6, 0.4, 0.8], [
        f"Will X happen by {d}?" for d in ["2025-01-01", "2025-02-01", "2025-03-01"]
    ])
    np.testing.assert_allclose(ConsistencyForecaster().predict(frame), [0.5, 0.5, 0.8])


def test_intersecting_threshold_and_deadline_ladders():
    frame = group([0.9, 0.8, 0.1, 0.7], [
        f"X above {threshold} by {deadline}?"
        for deadline in ["2025-01-01", "2026-01-01"]
        for threshold in [10, 20]
    ])
    model = ConsistencyForecaster()
    adjusted = model.predict(frame)
    grid = adjusted.reshape(2, 2)  # Rows: deadlines; columns: thresholds.
    assert np.all(np.diff(grid, axis=1) <= 1e-12)
    assert np.all(np.diff(grid, axis=0) >= -1e-12)
    # All four constraints bind for this fixture's least-squares projection.
    np.testing.assert_allclose(adjusted, [0.625] * 4, atol=1e-12, rtol=0)
    features = model.incoherence_features(frame)
    np.testing.assert_allclose(features.adj_minus_market, adjusted - frame.market_p)
    np.testing.assert_allclose(features.incoherence_abs, abs(adjusted - frame.market_p))
    shuffled = frame.sample(frac=1, random_state=3)
    np.testing.assert_allclose(model.predict(shuffled), pd.Series(
        adjusted, index=frame.index).loc[shuffled.index], atol=1e-12, rtol=0)


@pytest.mark.parametrize("field", ["event_id", "snapshot_ts"])
def test_separate_events_or_hours_do_not_mix(field):
    frame = group([0.6, 0.7], ["X above 10?", "X above 20?"])
    frame[field] = ["a", "b"] if field == "event_id" else pd.to_datetime(
        ["2024-01-01T00:00:00Z", "2024-01-01T01:00:00Z"])
    np.testing.assert_array_equal(ConsistencyForecaster().predict(frame), frame.market_p)


def test_unrelated_stems_and_percent_units_do_not_mix():
    frame = group([0.1, 0.9], ["X above 10%?", "X above 20?"])
    np.testing.assert_array_equal(ConsistencyForecaster().predict(frame), frame.market_p)
    frame.question = ["X above 10?", "Y above 20?"]
    np.testing.assert_array_equal(ConsistencyForecaster().predict(frame), frame.market_p)


def test_later_quote_in_same_hour_cannot_change_earlier_prediction():
    frame = group([0.6, 0.7], ["X above 10?", "X above 20?"])
    frame["snapshot_ts"] = pd.to_datetime(
        ["2024-01-01T00:01:00Z", "2024-01-01T00:20:00Z"])
    np.testing.assert_array_equal(ConsistencyForecaster().predict(frame), frame.market_p)


@pytest.mark.parametrize("flag", ["neg_risk", "is_mutually_exclusive"])
def test_three_outcome_book_requires_every_member(flag):
    frame = group([0.6, 0.3, 0.3], group_complete=True, group_expected_count=3,
                  **{flag: True})
    model = ConsistencyForecaster()
    np.testing.assert_allclose(model.predict(frame), [0.5, 0.25, 0.25])
    for missing in range(3):
        partial = frame.drop(index=frame.index[missing])
        np.testing.assert_array_equal(model.predict(partial), partial.market_p)
        np.testing.assert_array_equal(model.incoherence_features(partial), 0)
    # Even a parseable ladder must not project a known incomplete exclusive book.
    frame.question = [f"X above {k}?" for k in [10, 20, 30]]
    partial = frame.iloc[1:]
    partial = partial.assign(market_p=[0.3, 0.6])
    np.testing.assert_array_equal(model.predict(partial), partial.market_p)


@pytest.mark.parametrize("counts", [
    [3, 3, None], [3, 3, 2], [2, 2, 2], [3.5] * 3, [True] * 3, ["3"] * 3,
])
def test_invalid_or_inconsistent_expected_count_disables_normalization(counts):
    frame = group([0.6, 0.3, 0.3], neg_risk=True, group_complete=True,
                  group_expected_count=counts)
    np.testing.assert_array_equal(ConsistencyForecaster().predict(frame), frame.market_p)


@pytest.mark.parametrize("ids", [["a", "a", "b"], ["a", "b", None]])
def test_book_requires_distinct_non_null_contract_ids(ids):
    frame = group([0.6, 0.3, 0.3], neg_risk=True, group_complete=True,
                  group_expected_count=3)
    frame.contract_id = ids
    np.testing.assert_array_equal(ConsistencyForecaster().predict(frame), frame.market_p)


def book_inputs():
    markets = market_frame([
        {
            "contract_id": f"fixture:{i}", "source": "fixture", "category": "test",
            "event_id": "event", "question": f"Outcome {i}?",
            "created_ts": "2024-01-01T00:00:00Z",
            "scheduled_close_ts": "2024-01-10T00:00:00Z",
            "resolved_ts": ("2024-01-10T01:00:00Z" if i < 2
                            else "2024-01-11T00:00:00Z"),
            "outcome": float(i == 0), "rules_text": "", "url": "",
            "is_real_money": False, "neg_risk": True, "group_complete": True,
            "group_expected_count": 3,
        }
        for i in range(3)
    ])
    prices = price_frame([
        (f"fixture:{i}", "2024-01-09T00:00:00Z", p)
        for i, p in enumerate([0.6, 0.3, 0.3])
    ])
    return markets, prices


@pytest.mark.parametrize("missing_price", [True, False])
def test_snapshot_filter_preserves_expected_count(missing_price):
    markets, prices = book_inputs()
    complete = build_snapshots(markets, prices, [24])
    np.testing.assert_allclose(ConsistencyForecaster().predict(complete), [0.5, 0.25, 0.25])
    if missing_price:
        prices = prices[prices.contract_id != "fixture:2"]
    else:
        prices.loc[prices.contract_id == "fixture:2", "ts"] -= pd.Timedelta(days=1)
    partial = build_snapshots(markets, prices, [24])
    assert len(partial) == 2
    assert partial.group_complete.all()
    assert partial.group_expected_count.eq(3).all()
    view = AsOfView(partial, pd.Timestamp("2024-01-09T00:00:00Z"))
    current = view.current(partial)
    np.testing.assert_array_equal(ConsistencyForecaster().predict(current), current.market_p)
    np.testing.assert_array_equal(ConsistencyLogitForecaster()._raw(current), 0)


def test_asof_resolution_filter_preserves_expected_count():
    snapshots = build_snapshots(*book_inputs(), horizons_hours=[24])
    view = AsOfView(snapshots, pd.Timestamp("2024-01-10T02:00:00Z"))
    history = view.history()
    assert len(history) == 2  # Third outcome is not resolved yet.
    assert history.group_complete.all()
    assert history.group_expected_count.eq(3).all()
    np.testing.assert_array_equal(ConsistencyForecaster().predict(history), history.market_p)
    hypothesis = ConsistencyLogitForecaster().fit(history)
    np.testing.assert_array_equal(hypothesis.mean_, [0, 0])
    np.testing.assert_array_equal(hypothesis._raw(history), 0)


def test_build_does_not_infer_expected_count_from_available_markets():
    markets, prices = book_inputs()
    snapshots = build_snapshots(markets.drop(columns="group_expected_count"), prices, [24])
    assert snapshots.group_expected_count.isna().all()
    np.testing.assert_array_equal(ConsistencyForecaster().predict(snapshots), snapshots.market_p)
