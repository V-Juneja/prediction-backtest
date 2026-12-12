"""Adaptive lower-tail diagnostic; separate from the upper-tail experiment."""
import json
from pathlib import Path

from pp.data.store import RawStore
from scripts.kalshi_weather_forecast_screen import construct, evaluate

store = RawStore()
forecasts = {}
for payload, meta in store.iter_records('iem'):
    forecasts[meta['target_date']] = json.loads(payload)['data']
result = {'scope':'adaptive exploratory lower tail; metadata and publication unaudited; no holdout or execution claim',
          'results':evaluate(construct(store.iter_records('kalshi'), forecasts, direction='below'))}
out = Path('reports/kalshi/weather_lower_tail_exploratory.json')
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result,indent=2))
