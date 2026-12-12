"""Resumable public Kalshi catalog ingestion. Raw bytes + SQLite research bridge."""
import argparse, hashlib, json, sqlite3, time, shutil
from pathlib import Path
from pp.data.http import PoliteClient
from pp.data.store import RawStore
from pp.data.sources.kalshi import BASE

ROOT=Path('data/kalshi_full')
def connect(root=ROOT):
 root.mkdir(parents=True,exist_ok=True)
 db=sqlite3.connect(root/'catalog.sqlite'); db.execute('PRAGMA journal_mode=WAL')
 db.executescript('''CREATE TABLE IF NOT EXISTS records(kind TEXT,id TEXT,payload TEXT,sha256 TEXT,PRIMARY KEY(kind,id));
 CREATE TABLE IF NOT EXISTS checkpoints(endpoint TEXT PRIMARY KEY,cursor TEXT,complete INTEGER,pages INTEGER);
 CREATE TABLE IF NOT EXISTS failures(ts REAL,endpoint TEXT,error TEXT);''')
 return db

def ingest(db, endpoint, key, client, store, max_pages=0):
 state=db.execute('SELECT cursor,complete,pages FROM checkpoints WHERE endpoint=?',(endpoint,)).fetchone()
 cursor,complete,pages=state or (None,0,0)
 if complete:return
 done=0
 while not max_pages or done<max_pages:
  if shutil.disk_usage(ROOT).free < 40*1024**3:raise RuntimeError('Collection stopped: less than 40 GiB disk free')
  params={'limit':1000} if key=='markets' else {}
  if cursor:params['cursor']=cursor
  response=client.get(BASE+endpoint,params=params); doc=response.json()
  if not isinstance(doc.get(key),list):raise ValueError(f'Missing {key}')
  nxt=doc.get('cursor') or None
  if nxt and nxt==cursor:raise ValueError('Repeated cursor')
  digest=hashlib.sha256(response.content).hexdigest()
  store.write_raw('kalshi_full',f'page-{time.time_ns()}-{digest[:12]}',response.content,{'url':BASE+endpoint,'params':params,'next_cursor':nxt})
  with db:
   for row in doc[key]:
    ident=row.get('ticker') or row.get('event_ticker')
    if not ident:raise ValueError('Missing stable identifier')
    payload=json.dumps(row,sort_keys=True)
    db.execute('INSERT OR REPLACE INTO records VALUES(?,?,?,?)',(key,ident,payload,hashlib.sha256(payload.encode()).hexdigest()))
   pages+=1;done+=1
   db.execute('INSERT OR REPLACE INTO checkpoints VALUES(?,?,?,?)',(endpoint,nxt,int(not nxt),pages))
  print(json.dumps({'endpoint':endpoint,'pages':pages,'rows':len(doc[key]),'complete':not nxt}),flush=True)
  if not nxt:break
  cursor=nxt

def report(db):
 series={r[0]:json.loads(r[1]) for r in db.execute("SELECT id,payload FROM records WHERE kind='series'")}
 counts={}; total=0
 for ident,payload in db.execute("SELECT id,payload FROM records WHERE kind='markets'"):
  m=json.loads(payload);s=series.get(m.get('series_ticker') or ident.split('-')[0],{})
  category=s.get('category') or 'Unclassified';counts[category]=counts.get(category,0)+1;total+=1
 result={'contracts':total,'categories':counts,'checkpoints':list(db.execute('SELECT * FROM checkpoints')),'limitations':['Catalog completeness is relative to API pagination, not proof every contract ever listed is exposed.','Historical metadata is ex post; never use revised close times as audited historical decision times.','No historical order-book depth or executable-fill guarantee.']}
 Path('reports/kalshi').mkdir(parents=True,exist_ok=True)
 Path('reports/kalshi/full_archive_coverage.json').write_text(json.dumps(result,indent=2))
 print(json.dumps(result,indent=2))

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--max-pages',type=int,default=0);p.add_argument('--report-only',action='store_true');a=p.parse_args()
 db=connect();client=PoliteClient(min_interval=.25);store=RawStore()
 try:
  if not a.report_only:
   for endpoint,key in [('/series','series'),('/historical/markets','markets'),('/markets','markets')]:
    try:ingest(db,endpoint,key,client,store,a.max_pages)
    except Exception as exc:
     with db:db.execute('INSERT INTO failures VALUES(?,?,?)',(time.time(),endpoint,str(exc)))
     raise
 finally:report(db)
