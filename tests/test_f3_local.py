import numpy as np
import pandas as pd
import pytest

from pp.forecasters.f3_local import F3Forecaster, LocalDecisionModel, contamination_flags


def test_contamination_unknown_and_boundary():
    rows = pd.DataFrame({"created_ts": ["2024-01-01", "2024-01-02", None]})
    np.testing.assert_array_equal(
        contamination_flags(rows, "2024-01-01T00:00:00Z"), [True, False, True]
    )
    assert contamination_flags(rows, None).all()
    assert contamination_flags(rows.drop(columns="created_ts"), None).all()


class FakeDecision:
    revision, dtype, device, batch_size = "test-revision", "float32", "cpu", 4

    def encode_state(self, context):
        self.context = context

    def decide(self, questions):
        assert all("Market probability" not in q and "outcome" not in q for q in questions)
        self.last_raw_logits = np.tile([1.0, 0.0], (len(questions), 1))
        return np.full(len(questions), 0.73105858)


def test_f3_cache_and_history_calibration(tmp_path):
    model = FakeDecision()
    rows = pd.DataFrame(
        {
            "question": ["Will A?", "Will B?"],
            "rules_text": ["", ""],
            "snapshot_ts": [pd.Timestamp("2025-01-01", tz="UTC")] * 2,
            "market_p": [0.1, 0.9],
            "outcome": [0, 1],
        }
    )
    f3 = F3Forecaster(decision_model=model, cache_dir=tmp_path).fit(rows)
    p = f3.predict(rows.drop(columns="outcome"))
    model.decide = lambda _: pytest.fail("cache must avoid inference")
    np.testing.assert_array_equal(f3.predict(rows), p)
    assert f3.contaminated_.all()
    entries = list(tmp_path.rglob("*.json"))
    assert len(entries) == 2 and '"logits":[1.0,0.0]' in entries[0].read_text()
    assert f3.calibrator.fallback_
    assert F3Forecaster(decision_model=model, cache_dir=tmp_path).fit(rows.iloc[:0])


@pytest.mark.local_model
def test_shared_prefix_matches_full_and_unbatched():
    # Random tiny GPT2 initialized locally: no weight download or unlicensed data.
    torch = pytest.importorskip("torch")
    transformers = pytest.importorskip("transformers")
    torch.manual_seed(2)
    config = transformers.GPT2Config(
        vocab_size=128,
        n_positions=512,
        n_embd=24,
        n_layer=2,
        n_head=2,
        attn_pdrop=0,
        resid_pdrop=0,
        embd_pdrop=0,
    )
    model = transformers.GPT2LMHeadModel(config)

    class Tokenizer:
        pad_token_id = 0

        def encode(self, text, **kwargs):
            special = {" Yes": [1], "Yes": [2], " yes": [3], " No": [4], "No": [5], " no": [6]}
            return special.get(text, [7 + ord(c) % 120 for c in text])

    local = LocalDecisionModel(model=model, tokenizer=Tokenizer(), device="cpu", batch_size=3)
    local.encode_state("As of 2026-11-29. Evidence: A happened.")
    questions = ["A happened?", "Is the substantially longer proposition true?", "B?"]
    cached = local.decide(questions)
    full = local.decide(questions, use_cache=False)
    local.batch_size = 1
    single = local.decide(questions)
    np.testing.assert_allclose(cached, full, atol=1e-3, rtol=0)
    np.testing.assert_allclose(cached, single, atol=1e-3, rtol=0)
    # Repeated calls must not mutate the prefix cache.
    np.testing.assert_allclose(local.decide(questions), cached, atol=1e-6)
    assert local.single_token_variants and local.yes_ids == [1, 2, 3]


def test_mocked_f3_no_lookahead(tmp_path):
    from pp.data.build import build_snapshots
    from pp.data.synthetic import make_synthetic
    from pp.harness import assert_no_lookahead

    frame = build_snapshots(*make_synthetic(300))
    assert_no_lookahead(
        lambda: F3Forecaster(decision_model=FakeDecision(), cache_dir=tmp_path),
        frame,
        min_train_resolved=10,
    )


def test_platt_uses_history_labels_only(tmp_path):
    history = pd.DataFrame(
        {
            "question": ["Will A?"] * 40,
            "snapshot_ts": [pd.Timestamp("2025-01-01", tz="UTC")] * 40,
            "outcome": [1] * 30 + [0] * 10,
        }
    )
    model = F3Forecaster(decision_model=FakeDecision(), cache_dir=tmp_path).fit(history)
    current = history.iloc[:2].copy()
    p = model.predict(current)
    current.outcome = 1 - current.outcome
    np.testing.assert_array_equal(p, model.predict(current))
    np.testing.assert_allclose(p, 0.75, atol=0.01)
    history.outcome = 1 - history.outcome
    other = F3Forecaster(decision_model=FakeDecision(), cache_dir=tmp_path).fit(history)
    np.testing.assert_allclose(other.predict(current), 0.25, atol=0.01)
