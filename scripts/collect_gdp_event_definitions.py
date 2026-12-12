"""Bounded public event metadata collection for GDP quarter identification."""

import json
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

from pp.data.http import PoliteClient
from pp.data.sources.kalshi import BASE
from pp.data.store import RawStore


def main():
    store = RawStore()
    source = 'kalshi_gdp_events_v1'
    events = set()
    for payload, _ in store.iter_records('kalshi_economics_research_v1'):
        events.update(m['event_ticker'] for m in json.loads(payload)['markets']
                      if m['ticker'].split('-')[0] in ('GDP', 'KXGDP'))
    if len(events) > 30:
        raise ValueError('Review expanded collection scope')
    cache = {m['event']: json.loads(p)['event'] for p, m in store.iter_records(source)}
    client = PoliteClient(min_interval=0.5)
    for event in sorted(events):
        if event not in cache:
            url = BASE + '/events/' + quote(event, safe='')
            params = {'with_nested_markets': 'false'}
            r = client.get(url, params=params)
            cache[event] = r.json()['event']
            store.write_raw(source, 'event-' + uuid4().hex, r.content,
                            {'url': url, 'params': params, 'event': event, 'kind': 'event'})
        print(event, cache[event].get('sub_title'), flush=True)
    out = Path('reports/kalshi/gdpnow_v1/event_definitions.json')
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({e: cache[e] for e in sorted(events)}, indent=2) + '\n')


if __name__ == '__main__':
    main()
