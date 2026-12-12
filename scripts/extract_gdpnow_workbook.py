"""Read-only extraction of the official live-era GDPNow archive.

Run with the bundled document Python (openpyxl); source workbook is never saved.
"""

import gzip
import hashlib
import io
import json
import math
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo


def quarter(value):
    if not isinstance(value, datetime):
        raise TypeError('Quarter must be an Excel date')
    return f'{value.year}Q{(value.month - 1) // 3 + 1}'


def finite(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError('Missing or invalid numeric forecast')
    return float(value)


def parse_archive(rows):
    forecasts, releases = {}, {}
    for number, row in enumerate(rows, 2):
        if not any(v is not None for v in row[:36]):
            continue
        issued, target = row[:2]
        if not isinstance(issued, datetime) or not isinstance(row[32], datetime):
            raise TypeError(f'Missing dates at TrackingArchives row {number}')
        key = quarter(target)
        if key < '2014Q2':
            raise ValueError('Pre-live row in live-era archive')
        release = {'target': key, 'publication_date': row[32].date().isoformat(),
                   'advance_saar_percent': finite(row[31])}
        if key in releases and releases[key] != release:
            raise ValueError(f'Conflicting release labels for {key}')
        releases[key] = release
        record = {'target': key, 'date': issued.date().isoformat(),
                  'forecast_saar_percent': finite(row[27]),
                  'available_assumed': (issued + timedelta(days=1)).replace(
                      tzinfo=ZoneInfo('America/New_York')).isoformat(),
                  'source_row': number}
        record['before_stated_release'] = issued < row[32]
        pair = (key, record['date'])
        if pair in forecasts:
            raise ValueError(f'Duplicate forecast at row {number}')
        forecasts[pair] = record
    if not forecasts:
        raise ValueError('Empty live-era archive')
    return list(forecasts.values()), sorted(releases.values(), key=lambda r: r['target'])


def main():
    import openpyxl

    raw = Path('data/raw/atlanta_gdpnow_v1/20261207/workbook.json.gz')
    meta = json.loads(raw.with_suffix('').with_suffix('.meta.json').read_text())
    payload = gzip.decompress(raw.read_bytes())
    if hashlib.sha256(payload).hexdigest() != meta['sha256']:
        raise ValueError('Workbook SHA mismatch')
    book = openpyxl.load_workbook(io.BytesIO(payload), read_only=True, data_only=True)
    rows = list(book['TrackingArchives'].values)
    if [rows[0][i] for i in (0, 1, 27, 31, 32)] != [
        'Forecast Date', 'Quarter being forecasted', 'GDP Nowcast',
        'Advance Estimate From BEA', 'Publication Date of Advance Estimate'
    ]:
        raise ValueError('Archive schema changed')
    forecasts, releases = parse_archive(rows[1:])
    by_target = {r['target']: r for r in releases}
    conflicts = []
    for number, row in enumerate(list(book['TrackRecord'].values)[1:], 2):
        if not isinstance(row[0], datetime) or quarter(row[0]) not in by_target:
            continue
        archived = by_target[quarter(row[0])]
        if row[3].date().isoformat() != archived['publication_date']:
            conflicts.append({'target': archived['target'], 'track_record_row': number,
                              'track_record_date': row[3].date().isoformat(),
                              'tracking_archives_date': archived['publication_date']})
        if abs(finite(row[2]) - archived['advance_saar_percent']) > 0.000001:
            raise ValueError('Advance estimates disagree across workbook sheets')
    out = Path('data/derived/gdpnow_v1/workbook.json')
    out.parent.mkdir(parents=True, exist_ok=True)
    result = {'source_url': meta['url'], 'raw_sha256': meta['sha256'],
              'retrieved_at': meta['fetched_at'], 'openpyxl_version': openpyxl.__version__,
              'forecasts': forecasts, 'releases': releases, 'date_conflicts': conflicts,
              'limitations': ['Retrospectively retrieved live-era archive; original publication snapshots unverified.',
                              'Next local midnight forecast availability assumed.',
                              'Release date conflicts require independent BEA verification before trading replay.',
                              'Advance estimates are unrounded; contract settlement may use rounded headline values.']}
    out.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({'forecasts': len(forecasts), 'quarters': len(releases), 'date_conflicts': conflicts}))


if __name__ == '__main__':
    main()
