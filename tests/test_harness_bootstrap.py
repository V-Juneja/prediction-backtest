import numpy as np
import pandas as pd
import pytest

from pp.harness import block_ids, paired_block_bootstrap


def test_identical_and_strongly_better_reproducible():
    b = np.linspace(0.2, 1, 80)
    blocks = np.repeat(np.arange(20), 4)
    null = paired_block_bootstrap(b, b, blocks)
    assert null["mean_diff"] == 0
    assert null["ci_lo"] <= 0 <= null["ci_hi"]
    assert null["p_one_sided"] == 1
    result = paired_block_bootstrap(b - 0.1, b, blocks, seed=42)
    assert result == paired_block_bootstrap(b - 0.1, b, blocks, seed=42)
    assert result["ci_hi"] < 0 and result["p_one_sided"] < 0.01
    assert result["n"] == 80 and result["n_blocks"] == 20


def test_whole_unequal_blocks_match_independent_reference():
    diff = np.array([-1, -1, -1, 2, 4, 4])
    blocks = ["a", "a", "a", "b", "c", "c"]
    rng = np.random.default_rng(123)
    reference = []
    for _ in range(250):
        selected = rng.integers(0, 3, 3)
        values = np.concatenate([diff[np.array(blocks) == ["a", "b", "c"][i]] for i in selected])
        reference.append(values.mean())
    result = paired_block_bootstrap(diff, np.zeros(6), blocks, n_boot=250, seed=123)
    np.testing.assert_allclose(
        [result["ci_lo"], result["ci_hi"]], np.quantile(reference, [0.025, 0.975])
    )
    assert result["p_one_sided"] == (1 + np.sum(np.array(reference) >= 0)) / 251
    assert result["mean_diff"] == diff.mean()


def test_close_week_and_cluster_keeps_horizons_together():
    frame = pd.DataFrame(
        {
            "contract_id": ["a", "a", "b", "c"],
            "snapshot_ts": pd.to_datetime(
                ["2023-12-29", "2024-01-03", "2024-01-02", "2024-01-02"], utc=True
            ),
            "scheduled_close_ts": pd.to_datetime(["2024-01-05"] * 4, utc=True),
            "cluster_id": ["x", "x", "x", "y"],
        }
    )
    ids = block_ids(frame)
    assert ids.iloc[0] == ids.iloc[1] == ids.iloc[2]
    assert ids.iloc[0] != ids.iloc[3]
    fallback = block_ids(frame.drop(columns=["scheduled_close_ts", "cluster_id"]))
    assert fallback.iloc[0] == fallback.iloc[1]
    frame.loc[1, "cluster_id"] = "changed"
    with pytest.raises(ValueError, match="stable"):
        block_ids(frame)


@pytest.mark.parametrize(
    "args", [([], [], []), ([1], [2, 3], [0]), ([np.nan], [0], [1]), ([1], [0], [None])]
)
def test_invalid_losses(args):
    with pytest.raises(ValueError):
        paired_block_bootstrap(*args)
