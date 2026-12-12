from scripts.kalshi_rain_amount_replay import replay


def setup():
    rows = [
        {
            "target": f"2022-06-0{i}",
            "resolved": i,
            "amount": str(i / 10),
            "features": [float(i)] * 10,
            "decision": i,
            "contracts": [],
        }
        for i in range(1, 6)
    ]
    rows.append(
        {
            "target": "2022-06-06",
            "resolved": 10000,
            "amount": "0.1",
            "features": [1.0] * 10,
            "decision": 6,
            "contracts": [{"ticker": "T", "threshold": "0.2"}],
        }
    )
    spec = {
        "models": ["qpf_pop_neighbors"],
        "minimum_training_days": 3,
        "maximum_training_days": 10,
        "neighbors": 2,
        "climatology_shrinkage_observations": 2,
        "minimum_net_edge": 0.05,
    }
    return rows, spec


def test_exact_registered_time_does_not_use_a_later_quote():
    days, spec = setup()
    orders, predictions, diagnostics = replay(days, {}, {"T": {7206: (0.1, 0.12)}}, spec)
    assert not orders and not predictions
    assert diagnostics["no_exact_entry_quote"] == 1


def test_dates_share_canonical_exposure_and_all_models_use_same_quote():
    days, spec = setup()
    spec["models"] = ["qpf_pop_neighbors", "historical_amount_control"]
    market = {"T": {"result": "yes", "settlement_ts": "2022-06-07T14:00:00Z"}}
    orders, predictions, _ = replay(days, market, {"T": {3606: (0.01, 0.02)}}, spec)
    assert set(orders) == set(spec["models"])
    assert {p["entry"] for p in predictions} == {3606}
    for group in orders.values():
        assert group[0].event == "NYC-RAIN-AMOUNT:2022-06-06"
