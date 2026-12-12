"""Nested-threshold research replay. Candle quotes NEVER certify fills.

Run with --collect-minute to fetch all hourly gross-crossing CPI pair-hours.
This adaptive minute audit is a diagnostic, not an out-of-sample test.
"""
import argparse
import hashlib
import json
import re
from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal
from itertools import combinations
from pathlib import Path
from uuid import uuid4

from pp.data.http import PoliteClient
from pp.data.store import RawStore
from pp.research.replay import Leg, Order, fee, simulate
from scripts.kalshi_evidence_suite import timestamp
from scripts.kalshi_range_replication import parse as parse_btc

OUT = Path('reports/kalshi/nested_threshold_v1')
SOURCE = 'kalshi_nested_threshold_minute_v1'
BASE = 'https://external-api.kalshi.com/trade-api/v2'


def cpi_definition(m):
    text = ' '.join(m.get('rules_primary', '').split())
    match = re.fullmatch(r'If the Consumer Price Index \(CPI\) increases by more than (-?\d+(?:\.\d+)?)% (.+), then the market resolves to Yes\.', text)
    if not match or m.get('strike_type') != 'greater' or m.get('notional_value_dollars') != '1.0000':
        return None
    strike = Decimal(match[1])
    if strike != Decimal(str(m['floor_strike'])):
        return None
    signature = [m.get('event_ticker'), match[2]] + [m.get(k) for k in ('rules_secondary', 'close_time', 'market_type', 'notional_value_dollars', 'settlement_bounds_type', 'settlement_timer_seconds')]
    return strike, json.dumps(signature, sort_keys=True)


def eligible_bar(bar, require_volume=True):
    try:
        bid = float(bar['yes_bid'].get('close_dollars', bar['yes_bid'].get('close')))
        ask = float(bar['yes_ask'].get('close_dollars', bar['yes_ask'].get('close')))
        volume = float(bar.get('volume_fp', bar.get('volume')) or 0)
        if 0 < bid <= ask < 1 and volume >= 0 and (not require_volume or volume > 0):
            return bid, ask, volume
    except (KeyError, TypeError, ValueError):
        pass
    return None


def load():
    markets, hourly = {}, defaultdict(dict)
    store = RawStore()
    hashes = set()
    for payload, meta in store.iter_records('kalshi'):
        doc = json.loads(payload)
        if meta['url'].endswith('/historical/markets'):
            for m in doc.get('markets', []):
                if m['ticker'].startswith('KXCPI-'):
                    markets[m['ticker']] = m
                    hashes.add(meta['sha256'])
        elif '/candlesticks' in meta['url'] and doc.get('ticker', '').startswith('KXCPI-'):
            hashes.add(meta['sha256'])
            for b in doc['candlesticks']:
                hourly[doc['ticker']][b['end_period_ts']] = b
    btc = json.loads(Path('reports/kalshi/range_replication_v2/selected_markets.json').read_text())
    markets.update(btc)
    return markets, hourly, hashes


def pairs_for(markets):
    groups = defaultdict(list)
    for ticker, m in markets.items():
        if ticker.startswith('KXCPI-'):
            parsed = cpi_definition(m)
        else:
            p = parse_btc(m)
            parsed = (p['values'][0], p['signature']) if p and p['op'] == 'above' else None
        if parsed and m.get('result') in ('yes', 'no') and timestamp(m.get('settlement_ts')):
            groups[parsed[1]].append((parsed[0], ticker))
    return [(lo, hi) for group in groups.values() for (a, lo), (b, hi) in combinations(sorted(group), 2) if a < b]


def scan(markets, pairs, bars, require_volume=True):
    checks, observations = 0, []
    dates = []
    for lo, hi in pairs:
        for ts in sorted(bars.get(lo, {}).keys() & bars.get(hi, {}).keys()):
            if not all(timestamp(markets[t]['open_time']) <= ts < min(timestamp(markets[t]['close_time']), timestamp(markets[t]['settlement_ts'])) for t in (lo, hi)):
                continue
            a, b = eligible_bar(bars[lo][ts], require_volume), eligible_bar(bars[hi][ts], require_volume)
            if a is None or b is None:
                continue
            checks += 1
            dates.append(ts)
            prices = (a[1], 1 - b[0])
            if sum(prices) >= 1 - 1e-9:
                continue
            observations.append({'lo': lo, 'hi': hi, 'ts': ts, 'prices': prices,
                'gross_floor_edge': 1 - sum(prices),
                'net_floor_edge_100': 1 - sum(p + fee(p, 100) for p in prices),
                'volume': [a[2], b[2]]})
    return {'eligible_pair_timestamps': checks, 'gross_crossings': len(observations),
        'events_checked': len({markets[t]['event_ticker'] for pair in pairs for t in pair if bars.get(t)}),
        'date_range_utc': [datetime.fromtimestamp(t, UTC).isoformat() for t in (min(dates), max(dates))] if dates else [],
        'observations': observations}


def collect(observations):
    store = RawStore()
    existing = {(m['ticker'], m['params']['end_ts']) for _, m in store.iter_records(SOURCE)}
    client = PoliteClient(min_interval=.2)
    requests = sorted({(t, r['ts']) for r in observations for t in (r['lo'], r['hi'])})
    for i, (ticker, end) in enumerate(requests):
        if (ticker, end) in existing:
            continue
        params = {'start_ts': end - 3600, 'end_ts': end, 'period_interval': 1}
        url = BASE + f'/historical/markets/{ticker}/candlesticks'
        response = client.get(url, params=params)
        response.raise_for_status()
        store.write_raw(SOURCE, 'minute-' + uuid4().hex, response.content,
                        {'url': url, 'params': params, 'ticker': ticker})
        print(f'Collected {i+1}/{len(requests)} {ticker}', flush=True)


def minute_bars(source, hashes):
    bars = defaultdict(dict)
    for payload, meta in RawStore().iter_records(source):
        if '/candlesticks' not in meta['url']:
            continue
        hashes.add(meta['sha256'])
        ticker = meta.get('ticker') or meta['url'].split('/markets/')[1].split('/')[0]
        for b in json.loads(payload).get('candlesticks', []):
            bars[ticker][b['end_period_ts']] = b
    return bars


def replay(markets, observations, fee_multiplier=1, slippage=0):
    # First profitable pair per event, selected by timestamp then ticker; no reuse of depth.
    seen, orders = set(), []
    for r in sorted(observations, key=lambda r: (r['ts'], r['lo'], r['hi'])):
        event = markets[r['lo']]['event_ticker']
        if event in seen or sum(p + fee(p, 100, fee_multiplier) + slippage for p in r['prices']) >= 1 - 1e-9:
            continue
        legs = tuple(Leg(t, side, p, float(markets[t]['result'] == side)) for t, side, p in zip((r['lo'], r['hi']), ('yes', 'no'), r['prices']))
        orders.append(Order('nested_threshold_assumed_bundle', event, r['ts'], max(timestamp(markets[t]['settlement_ts']) for t in (r['lo'], r['hi'])), legs))
        seen.add(event)
    result, rows = simulate(orders, bankroll=10000, event_cap=100, contracts=100, fee_multiplier=fee_multiplier, slippage=slippage)
    # The simulator models a complete bundle. It does not provide fill evidence.
    return {'status': 'CONDITIONAL_ON_BOTH_LEGS_FILLING', 'summary': result, 'trades': rows}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--collect-minute', action='store_true')
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    markets, hourly, hashes = load()
    pairs = pairs_for(markets)
    h = scan(markets, pairs, hourly)
    if args.collect_minute:
        collect(h['observations'])
    cpi_minute = minute_bars(SOURCE, hashes)
    btc_minute = minute_bars('kalshi_range_replication_minute_v2', hashes)
    minute = {**cpi_minute, **btc_minute}
    cpi = scan(markets, [(a,b) for a,b in pairs if a.startswith('KXCPI-')], minute)
    btc = scan(markets, [(a,b) for a,b in pairs if a.startswith('KXBTCD-')], minute)
    report = {'generated_at': datetime.now(UTC).isoformat(), 'strategy': 'lower threshold YES + higher threshold NO',
        'scope': 'All archived KXCPI hourly candles; adaptive minute audit of every gross-crossing CPI pair-hour; existing four-hour BTC threshold minute sample on 2026-10-05',
        'fee_model': 'Harness standard taker fee: ceil_cent(0.07*N*p*(1-p)) per leg; multiplier=1 assumed. Conservative cent rounding; original historical series schedules not authenticated.',
        'primary_quote_filter': 'Positive trade volume on both legs during the candle, valid noncrossed interior bid/ask, before close and settlement. Volume is not capacity.',
        'sizing': '$10,000 initial bankroll, $100/event, maximum 100 equal-unit pairs, one entry per event, hold through both settlements',
        'hourly': h, 'cpi_minute': cpi, 'btc_minute': btc,
        'fill_evidence': {'historical_orderbook_depth': False, 'order_acknowledgements': False, 'verified_two_leg_fills': 0,
            'fill_rate': None, 'verified_realized_profit': None,
            'reason': 'Candles contain neither contemporaneous cross-market depth nor order acknowledgements. Volume is not executable size. No funded orders sent.'},
        'conditional_replays': {}, 'raw_sha256': sorted(hashes),
        'zero_volume_included_sensitivity': {name: scan(markets, subset, data, require_volume=False) for name, subset, data in [('cpi_hourly', [(a,b) for a,b in pairs if a.startswith('KXCPI-')], hourly), ('cpi_minute', [(a,b) for a,b in pairs if a.startswith('KXCPI-')], minute), ('btc_minute', [(a,b) for a,b in pairs if a.startswith('KXBTCD-')], minute)]},
        'limitations': ['Minute closes can be asynchronous or stale; do not establish both legs could fill.', 'CPI minute audit is selected using hourly anomalies, not an independent sample.', 'No historical rule-version verification; conditional normal resolution/fallback compatibility only.', 'No second-level latency, partial-fill or liquidation P&L can be estimated from these candles.', 'This sample does not cover all Kalshi contracts or all trading history.']}
    for name, sample in [('cpi_hourly', h), ('cpi_minute', cpi), ('btc_minute', btc)]:
        report['conditional_replays'][name] = {str(slip): replay(markets, sample['observations'], slippage=slip) for slip in (0, .01, .02)}
        report['conditional_replays'][name]['double_fees'] = replay(markets, sample['observations'], fee_multiplier=2)
    for name, sample in report['zero_volume_included_sensitivity'].items():
        sample['conditional_replay'] = replay(markets, sample['observations'])
    (OUT/'report.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({k: {a:b for a,b in report[k].items() if a!='observations'} for k in ('hourly','cpi_minute','btc_minute')}, indent=2))
    print(json.dumps({k:{s:v['summary'] for s,v in x.items()} for k,x in report['conditional_replays'].items()}, indent=2))


if __name__ == '__main__':
    main()
