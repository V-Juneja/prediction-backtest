from scripts.audit_gdp_contracts import audit, headline


def inputs(value='2.8', result='no', advance=True):
    rule = 'If real GDP (Advance Estimate) increases by more than 2.8, then the market resolves to Yes.'
    if not advance:
        rule = rule.replace(' (Advance Estimate)', '')
    return ({'X': {'event_ticker': 'E', 'ticker': 'X', 'rules_primary': rule,
                   'expiration_value': value, 'result': result}},
            {'E': {'sub_title': 'In Q3 2024'}},
            [{'target': '2024Q3', 'advance_saar_percent': 2.824836}])


def test_rounding_and_strict_above_are_distinct():
    assert str(headline(-0.27605)) == '-0.3'
    row, = audit(*inputs())
    assert len(row['admitted']) == 1
    row, = audit(*inputs(result='yes'))
    assert row['exclusions'] == {'binary_label_rule_conflict': 1}


def test_fallback_value_and_missing_original_definition_rejected():
    row, = audit(*inputs(value='3.8'))
    assert row['exclusions'] == {'contract_value_differs_from_bea_advance': 1}
    row, = audit(*inputs(advance=False))
    assert row['exclusions'] == {'original_advance_estimate_rule_required': 1}
