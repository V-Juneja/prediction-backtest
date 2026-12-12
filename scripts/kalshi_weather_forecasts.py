"""Acquire bounded historical KNYC forecasts for collected Kalshi weather dates."""
from __future__ import annotations

import json
from datetime import datetime, timedelta

from pp.data.http import PoliteClient
from pp.data.store import RawStore

URL = 'https://mesonet.agron.iastate.edu/api/1/mos.json'


def weather_dates(records):
    dates=set()
    for payload, meta in records:
        if not meta['url'].endswith('/historical/markets'):
            continue
        for market in json.loads(payload).get('markets',[]):
            ticker=market.get('ticker','')
            if ticker.startswith('KXHIGHNY-'):
                try:
                    dates.add(datetime.strptime(ticker.split('-')[1],'%y%b%d').date())
                except (ValueError,IndexError):
                    continue
    return sorted(dates)


def fetch(store, client=None):
    client=client or PoliteClient(min_interval=.25)
    dates=weather_dates(store.iter_records('kalshi'))
    existing = {meta.get('target_date') for _, meta in store.iter_records('iem')}
    count=0
    for date in dates:
        if date.isoformat() in existing:
            continue
        runtime=(date-timedelta(days=1)).isoformat()+' 12:00Z'
        params={'station':'KNYC','model':'GFS','runtime':runtime}
        response=client.get(URL,params=params)
        doc=response.json()
        if not isinstance(doc,dict) or not isinstance(doc.get('data'),list):
            raise TypeError('Unexpected IEM MOS response')
        store.write_raw('iem',f'mos-{date:%Y%m%d}',response.content,
                        {'url':URL,'params':params,'target_date':date.isoformat()})
        count+=1
    return count


if __name__=='__main__':
    print(f'Collected {fetch(RawStore())} forecast responses')
