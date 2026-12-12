import json
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

import numpy as np
import pandas as pd
import pytest

from pp.forecasters.base import ForecasterUnavailable
from pp.forecasters.f2_jev import JevClient, JevForecaster
from pp.harness.runner import walk_forward_predict
from pp.llm.budget import BudgetExceeded, BudgetLedger
from pp.llm.cache import ResponseCache


@pytest.fixture
def configured(monkeypatch, tmp_path):
    monkeypatch.setenv("JEV_API_KEY", "mock-credential-do-not-disclose")
    monkeypatch.setenv("JEV_MODEL_VERSION", "jev-1.14.0")
    monkeypatch.setenv("JEV_BASE_URL", "https://api.typesafe.ai")
    monkeypatch.setenv("PP_BUDGET_USD", "0")
    return ResponseCache(tmp_path / "cache"), tmp_path / "ledger.jsonl"


def response():
    return {
        "model": "jev-1.14.0",
        "answers": {"forecast": {"noul": 0.7}},
        "usage": {"input_tokens": 12, "output_tokens": 0},
    }


@pytest.mark.parametrize("budget", [None, "0"])
def test_zero_budget_never_dispatches(configured, monkeypatch, budget):
    cache, path = configured
    if budget is None:
        monkeypatch.delenv("PP_BUDGET_USD")
        monkeypatch.setattr("pp.llm.budget.get_secret", lambda name: None)
    transport = Mock()
    client = JevClient(transport, cache=cache, ledger=BudgetLedger(path))
    with pytest.raises(BudgetExceeded):
        client.ask("as of today", "yes?")
    transport.assert_not_called()
    assert not path.exists()


def test_cache_precedes_credentials_budget_and_transport(configured, monkeypatch, caplog):
    cache, path = configured
    transport = Mock(return_value=response())
    ledger = BudgetLedger(path, 1)
    client = JevClient(transport, cache=cache, ledger=ledger)
    assert client.ask("state", "question") == 0.7
    assert transport.call_count == 1
    entries = list(cache.dir.glob("*.json"))
    entry = json.loads(entries[0].read_text())
    assert entry["fetched_at"] and entry["model_version"] == "jev-1.14.0"
    assert entry["request"]["request_body"]["state"] == "state"
    with pytest.raises(FileExistsError):
        cache.put(entry["request"], {"overwrite": True})
    assert json.loads(entries[0].read_text()) == entry
    client.ledger = Mock()
    client._key = None
    client.transport = Mock()
    assert client.ask("state", "question") == 0.7
    assert not client.ledger.mock_calls and not client.transport.mock_calls
    key = "mock-credential-do-not-disclose"
    assert key not in repr(client) + caplog.text + entries[0].read_text() + path.read_text()


@pytest.mark.parametrize("version", ["latest", "jev-stable", "", "jev-current-1", "jev", "jev-1"])
def test_aliases_rejected(configured, monkeypatch, version):
    monkeypatch.setenv("JEV_MODEL_VERSION", version)
    with pytest.raises(ValueError, match="pinned"):
        JevClient()


def test_transport_errors_redacted_and_reserved(configured, caplog):
    cache, path = configured
    key = "mock-credential-do-not-disclose"
    client = JevClient(
        Mock(side_effect=RuntimeError(key)), cache=cache, ledger=BudgetLedger(path, 1)
    )
    with pytest.raises(ForecasterUnavailable) as error:
        client.ask("state", "question")
    assert key not in str(error.value) + repr(client) + caplog.text
    assert client.ledger.spent() > 0
    assert not list(cache.dir.glob("*.json"))


def test_live_transport_blocked_by_terms(configured):
    cache, path = configured
    client = JevClient(cache=cache, ledger=BudgetLedger(path, 1))
    with pytest.raises(ForecasterUnavailable, match="terms"):
        client.ask("state", "question")
    assert client.ledger.spent() == 0


def test_reservations_are_atomic(tmp_path):
    path = tmp_path / "ledger.jsonl"

    def reserve(_):
        try:
            BudgetLedger(path, 1).reserve(0.6)
            return True
        except BudgetExceeded:
            return False

    with ThreadPoolExecutor(4) as pool:
        assert sum(pool.map(reserve, range(8))) == 1
    assert BudgetLedger(path, 1).spent() == 0.6


@pytest.mark.parametrize("value", [-1, np.nan, np.inf])
def test_invalid_budget(value, tmp_path):
    with pytest.raises(ValueError):
        BudgetLedger(tmp_path / "ledger", value)


def test_prompt_variants_and_runner_blocked(configured):
    rows = pd.DataFrame(
        [
            {
                "question": "Will A happen?",
                "rules_text": "Rule A",
                "snapshot_ts": pd.Timestamp("2025-01-01", tz="UTC"),
                "market_p": 0.4,
            }
        ]
    )
    for price in [False, True]:
        client = Mock()
        client.ask.return_value = 0.7
        model = JevForecaster(client, with_price=price).fit(rows)
        np.testing.assert_allclose(model.predict(rows), [0.7])
        state = client.ask.call_args.args[0]
        assert all(s in state for s in ["Will A happen?", "Rule A", "2025-01-01"])
        assert ("Market probability" in state) == price
    from pp.data.build import build_snapshots
    from pp.data.synthetic import make_synthetic

    frame = build_snapshots(*make_synthetic(300))
    result = walk_forward_predict(JevForecaster, frame, min_train_resolved=10)
    assert result.empty and result.attrs["status"] == "blocked"


def test_mocked_jev_no_lookahead(tmp_path, monkeypatch):
    from pp.data.build import build_snapshots
    from pp.data.synthetic import make_synthetic
    from pp.harness import assert_no_lookahead

    class OfflineClient:
        def ask(self, state, question):
            assert "outcome" not in state and "resolved_ts" not in state
            return 0.6

    frame = build_snapshots(*make_synthetic(300))
    assert_no_lookahead(lambda: JevForecaster(client=OfflineClient()), frame, min_train_resolved=10)


def test_bad_response_and_echo_never_cached(configured):
    cache, path = configured
    for payload in [
        dict(response(), model="jev-1.13.0"),
        dict(response(), answers={"forecast": {"noul": float("inf")}}),
        dict(response(), echo="mock-credential-do-not-disclose"),
    ]:
        client = JevClient(Mock(return_value=payload), cache=cache, ledger=BudgetLedger(path, 1))
        with pytest.raises((ValueError, ForecasterUnavailable)):
            client.ask("state", "question")
        assert not list(cache.dir.glob("*.json"))
