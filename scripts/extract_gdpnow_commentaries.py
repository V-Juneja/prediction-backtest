"""Extract dated headline nowcasts; never infer values from later comparisons."""

import json
import re
from datetime import datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo

from pp.data.store import RawStore


class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.hidden += 1

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden and data.strip():
            self.parts.append(data.strip())


PATTERN = re.compile(
    r"(?P<date>[A-Z][a-z]+ \d{1,2}, \d{4})\s+"
    r"The GDPNow model estimate for real GDP growth "
    r"\(seasonally adjusted annual rate\) in the "
    r"(?P<quarter>first|second|third|fourth) quarter of (?P<year>\d{4}) "
    r"is (?P<value>-?\d+(?:\.\d+)?) percent on "
    r"(?P<short>[A-Z][a-z]+ \d{1,2})(?=[, .])"
)


def extract(payload):
    parser = Text()
    parser.feed(payload.decode("utf-8"))
    text = " ".join(parser.parts)
    rows = []
    for match in PATTERN.finditer(text):
        date = datetime.strptime(match['date'], "%B %d, %Y")
        if date.strftime("%B ") + str(date.day) != match['short']:
            raise ValueError("Heading and forecast date disagree")
        # Date-only archive: conservatively admit at next local midnight.
        available = (date + timedelta(days=1)).replace(tzinfo=ZoneInfo("America/New_York"))
        rows.append({
            "date": date.date().isoformat(),
            "target": f"{match['year']}Q{['first', 'second', 'third', 'fourth'].index(match['quarter']) + 1}",
            "forecast_saar_percent": float(match['value']),
            "available_assumed": available.isoformat(),
        })
    if not rows:
        raise ValueError("Missing headlines")
    unique = {}
    for row in rows:
        if row['date'] in unique and unique[row['date']] != row:
            raise ValueError("Conflicting duplicate update dates")
        unique[row['date']] = row
    return sorted(unique.values(), key=lambda r: r['date'])


def main():
    records = [(p, m) for p, m in RawStore().iter_records('atlanta_gdpnow_v1')
               if m.get('kind') == 'forecast_commentaries']
    if len(records) != 1:
        raise ValueError("Select an explicit archive snapshot")
    payload, meta = records[0]
    rows = extract(payload)
    out = Path('data/derived/gdpnow_v1/commentaries.json')
    out.parent.mkdir(parents=True, exist_ok=True)
    result = {
        'source_url': meta['url'], 'raw_sha256': meta['sha256'],
        'retrieved_at': meta['fetched_at'], 'forecasts': rows,
        'coverage': {q: sum(r['target'] == q for r in rows) for q in sorted({r['target'] for r in rows})},
        'limitations': ['Retrospectively retrieved dated archive, not authenticated original publication snapshots.',
                         'Next local midnight availability is an assumption; publication time unavailable.',
                         'Recent commentary archive alone does not provide the full live-era training history.'],
    }
    out.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({'updates': len(rows), 'coverage': result['coverage'], 'output': str(out)}))


if __name__ == '__main__':
    main()
