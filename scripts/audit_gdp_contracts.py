"""Match explicit event quarters to GDPNow and check rounded payoff labels."""

import json
import re
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from pp.data.store import RawStore


def headline(value):
    return Decimal(str(value)).quantize(Decimal('0.1'), rounding=ROUND_HALF_UP)


def audit(markets, definitions, releases):
    by_target = {r['target']: r for r in releases}
    groups = defaultdict(list)
    for m in markets.values():
        groups[m['event_ticker']].append(m)
    results = []
    for event, group in sorted(groups.items()):
        match = re.fullmatch(r'In Q([1-4]) (20\d{2})', definitions[event]['sub_title'])
        if not match:
            raise ValueError('Ambiguous event quarter')
        target = f'{match[2]}Q{match[1]}'
        actual = headline(by_target[target]['advance_saar_percent'])
        reasons = defaultdict(int)
        eligible = []
        for m in group:
            text = ' '.join(m.get('rules_primary', '').split())
            threshold = re.search(r'increases by more than (-?\d+(?:\.\d+)?)', text)
            if not threshold:
                reasons['missing_explicit_threshold'] += 1
                continue
            threshold = Decimal(threshold[1])
            label = Decimal(str(m['expiration_value']).removesuffix('%'))
            if label != actual:
                reasons['contract_value_differs_from_bea_advance'] += 1
                continue
            if m.get('result') not in ('yes', 'no') or (actual > threshold) != (m['result'] == 'yes'):
                reasons['binary_label_rule_conflict'] += 1
                continue
            if 'Advance Estimate' not in text:
                reasons['original_advance_estimate_rule_required'] += 1
                continue
            eligible.append({'ticker': m['ticker'], 'threshold': str(threshold)})
        results.append({'event': event, 'target': target, 'official_headline': str(actual),
                        'contract_values': sorted({str(m['expiration_value']) for m in group}),
                        'contracts': len(group), 'admitted': eligible, 'exclusions': dict(reasons)})
    return results


def main():
    markets = {}
    for payload, _ in RawStore().iter_records('kalshi_economics_research_v1'):
        for m in json.loads(payload)['markets']:
            if m['ticker'].split('-')[0] in ('GDP', 'KXGDP'):
                markets[m['ticker']] = m
    out = Path('reports/kalshi/gdpnow_v1')
    releases = json.loads(Path('data/derived/gdpnow_v1/workbook.json').read_text())['releases']
    rows = audit(markets, json.loads((out / 'event_definitions.json').read_text()), releases)
    (out / 'contract_audit.json').write_text(json.dumps({'events': rows}, indent=2) + '\n')
    for r in rows:
        print(r['event'], r['target'], len(r['admitted']), r['exclusions'])


if __name__ == '__main__':
    main()
