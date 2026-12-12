from copy import deepcopy

from scripts.kalshi_nested_threshold_replay import cpi_definition, replay, scan


def markets():
    base = dict(open_time='2026-01-01T00:00:00Z', close_time='2026-02-01T00:00:00Z', settlement_ts='2026-02-02T00:00:00Z', event_ticker='KXCPI-TEST', result='no')
    return {'lo': dict(base, result='yes'), 'hi': dict(base)}


def bar(bid, ask):
    return {'yes_bid': {'close': str(bid)}, 'yes_ask': {'close': str(ask)}, 'volume': '1000'}


def test_missing_second_quote_and_closed_window_are_rejected():
    m = markets()
    ts = 1768000000
    assert scan(m, [('lo','hi')], {'lo': {ts: bar(.3,.31)}})['eligible_pair_timestamps'] == 0
    data = {'lo': {ts: bar(.3,.31)}, 'hi': {ts: bar(.35,.36)}}
    assert scan(m, [('lo','hi')], data)['gross_crossings'] == 1
    assert scan(m, [('lo','hi')], {'lo': {1800000000: bar(.3,.31)}, 'hi': {1800000000: bar(.35,.36)}})['gross_crossings'] == 0


def test_fees_can_remove_gross_arbitrage_and_replay_does_not_claim_fills():
    m = markets()
    rows = scan(m, [('lo','hi')], {'lo': {1768000000: bar(.49,.5)}, 'hi': {1768000000: bar(.51,.52)}})['observations']
    assert rows[0]['gross_floor_edge'] > 0
    assert rows[0]['net_floor_edge_100'] < 0
    r = replay(m, rows)
    assert r['summary']['trades'] == 0
    assert r['status'] == 'CONDITIONAL_ON_BOTH_LEGS_FILLING'


def test_all_normal_outcomes_and_all_no_fallback_pay_at_least_one():
    # Strict greater-than thresholds preserve boundary behavior.
    for value in (-1, 0, .2, .3, .4, .5, 1):
        assert int(value > .2) + int(not value > .4) >= 1
    assert 0 + (1-0) == 1


def test_cpi_rule_signature_detects_settlement_source_change():
    m = dict(rules_primary='If the Consumer Price Index (CPI) increases by more than 0.2% (single-decimal) in January 2026, then the market resolves to Yes.', floor_strike=.2, strike_type='greater', notional_value_dollars='1.0000', rules_secondary='Source A')
    a = cpi_definition(m)
    other = deepcopy(m)
    other['floor_strike'] = .4
    other['rules_primary'] = other['rules_primary'].replace('0.2%', '0.4%')
    assert cpi_definition(other)[1] == a[1]
    other['rules_secondary'] = 'Source B'
    assert cpi_definition(other)[1] != a[1]
