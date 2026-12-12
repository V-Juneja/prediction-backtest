"""Static contract grouping, timing/category guards, and portfolio caps."""

import numpy as np
import pandas as pd
import pytest

from pp.clustering import UnionFind, apply_cluster_caps, cluster_contracts


def markets():
    return pd.DataFrame(
        {
            "contract_id": ["a", "b", "c", "d", "e", "f"],
            "event_id": ["same", "same", None, None, None, None],
            "question": [
                "Will Boston win the basketball championship?",
                "Hurricane landfall?",
                "Will Boston win the basketball championship?",
                "Inflation above target?",
                "Will Boston win the basketball championship?",
                "Will Boston win the basketball championship?",
            ],
            "category": ["sports", "weather", "sports", "economics", "sports", "politics"],
            "scheduled_close": [
                "2026-01-01",
                "2026-01-01",
                "2026-01-08",
                "2026-01-01",
                "2026-02-01",
                "2026-01-01",
            ],
        }
    )


def test_union_find():
    uf = UnionFind()
    uf.union("a", "b")
    uf.union("c", "d")
    uf.union("b", "d")
    assert uf.find("a") == uf.find("c")
    assert uf.find("x") != uf.find("a")
    with pytest.raises(ValueError):
        uf.find([])


def test_event_text_and_guards():
    clusters = cluster_contracts(markets())
    assert clusters.a == clusters.b == clusters.c
    assert len(set(clusters[["a", "d", "e", "f"]])) == 4
    assert clusters.index.name == "contract_id"
    assert clusters.name == "cluster_id"


def test_no_lookahead_columns():
    frame = markets()
    expected = cluster_contracts(frame)
    for field in ("outcome", "final_volume", "final_liquidity", "resolved_ts"):
        frame[field] = np.arange(len(frame))
    pd.testing.assert_series_equal(cluster_contracts(frame), expected)
    frame["outcome"] = frame.outcome[::-1].to_numpy()
    pd.testing.assert_series_equal(cluster_contracts(frame), expected)


def test_empty_missing_and_tokenless():
    assert cluster_contracts(pd.DataFrame()).empty
    frame = markets().iloc[:2].copy()
    frame["event_id"] = None
    frame["question"] = ["", None]
    assert cluster_contracts(frame).nunique() == 2
    frame["question"] = "!!!"
    assert cluster_contracts(frame).nunique() == 2
    frame["question"] = "Identical words"
    frame["category"] = None
    assert cluster_contracts(frame).nunique() == 2
    frame["category"] = "same"
    frame["scheduled_close"] = None
    assert cluster_contracts(frame).nunique() == 2


def test_caps_align_proportionally_without_mutation():
    stakes = pd.Series([30.0, 70.0, 5.0, 0.0], index=["a", "b", "c", "d"], name="stake")
    clusters = pd.Series([1, 0, 0, 2], index=["c", "b", "a", "d"])
    result = apply_cluster_caps(stakes, clusters, bankroll=100, cluster_cap=0.2)
    pd.testing.assert_series_equal(
        result, pd.Series([6.0, 14.0, 5.0, 0.0], index=stakes.index, name="stake")
    )
    assert stakes.a == 30
    assert apply_cluster_caps(stakes, clusters, 0, 0.2).sum() == 0
    assert apply_cluster_caps(stakes, clusters, 100, 0).sum() == 0
    assert apply_cluster_caps(pd.Series(dtype=float), pd.Series(dtype=int), 100, 0.2).empty


@pytest.mark.parametrize("kind", ["missing_column", "duplicate", "null_id", "bad_date", "bad_text"])
def test_invalid_markets(kind):
    frame = markets()
    if kind == "missing_column":
        frame = frame.drop(columns="category")
    elif kind == "duplicate":
        frame.loc[1, "contract_id"] = "a"
    elif kind == "null_id":
        frame.loc[0, "contract_id"] = None
    elif kind == "bad_date":
        frame.loc[0, "scheduled_close"] = "not a date"
    else:
        frame["question"] = frame.question.astype(object)
        frame.loc[0, "question"] = 2
    with pytest.raises(ValueError):
        cluster_contracts(frame)


@pytest.mark.parametrize(
    "stakes,clusters,bankroll,cap",
    [
        (pd.Series([1], index=["a"]), pd.Series(dtype=int), 100, 0.2),
        (pd.Series([-1]), pd.Series([1]), 100, 0.2),
        (pd.Series([np.nan]), pd.Series([1]), 100, 0.2),
        (pd.Series([1]), pd.Series([None]), 100, 0.2),
        (pd.Series([1]), pd.Series([1]), -1, 0.2),
        (pd.Series([1]), pd.Series([1]), 100, 2),
    ],
)
def test_invalid_caps(stakes, clusters, bankroll, cap):
    with pytest.raises(ValueError):
        apply_cluster_caps(stakes, clusters, bankroll, cap)


def test_invalid_threshold():
    with pytest.raises(ValueError):
        cluster_contracts(markets(), text_threshold=1.1)
