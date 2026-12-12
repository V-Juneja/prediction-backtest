import math

import numpy as np

from scripts.kalshi_joint_poll_model import aggregate, joint_positive, posterior


def test_scalar_gaussian_update_matches_closed_form():
    mean, cov = posterior([0], [[100]], [0], [5], np.array([[25]]))
    assert np.allclose(mean, [4])
    assert np.allclose(cov, [[20]])


def test_national_observation_moves_unobserved_state_through_shared_prior():
    mean, cov = posterior([0, 2], [[100, 100], [100, 125]], [0], [5], np.array([[25]]))
    assert np.allclose(mean, [4, 6])
    assert np.linalg.eigvalsh(cov).min() >= 0
    assert np.allclose(cov, cov.T)
    assert cov[1, 1] < 125


def test_joint_probability_reflects_correlation_and_obeys_marginal_bounds():
    assert math.isclose(joint_positive(0, 0, 1, 1, 0), 0.25, abs_tol=1e-8)
    assert math.isclose(joint_positive(0, 0, 1, 1, 0.5), 1 / 3, abs_tol=1e-8)


def test_sample_weight_cap_and_question_deduplication():
    rows = [
        {
            "pollster": "A",
            "end_date": "2024-10-21",
            "margin": 2,
            "sample_size": 10000,
            "question_id": "1",
        },
        {
            "pollster": "A",
            "end_date": "2024-10-21",
            "margin": 2,
            "sample_size": 10000,
            "question_id": "1",
        },
        {
            "pollster": "B",
            "end_date": "2024-10-21",
            "margin": 0,
            "sample_size": 2000,
            "question_id": "2",
        },
    ]
    r = aggregate(rows, "2024-10-22", {}, 2)
    assert math.isclose(r["margin"], 1)
    assert r["pollsters"] == 2
    assert r["members"][0]["question_ids"] == ["1"]
