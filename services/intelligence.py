import os,time,re,statistics,shutil,sqlite3,threading
from pathlib import Path
from urllib.parse import urlsplit
from datetime import datetime,timezone
import requests
DAY=86400
DEFAULTS={'discount':25,'saving':500,'minimum':500,'maximum':10000,'stores':3,'db_mb':1024,'telegram':0}
def init(db):
 with db() as c:
  c.executescript('''CREATE TABLE IF NOT EXISTS product_identity(offer INTEGER PRIMARY KEY,gtin TEXT, status TEXT, ts INTEGER); CREATE TABLE IF NOT EXISTS watchlist(offer INTEGER PRIMARY KEY,target REAL); CREATE TABLE IF NOT EXISTS daily_prices(offer INTEGER,day INTEGER,low REAL,high REAL,last REAL,last_ts INTEGER,n INTEGER,PRIMARY KEY(offer,day)); CREATE TABLE IF NOT EXISTS resource_samples(ts INTEGER PRIMARY KEY,bytes INTEGER,free INTEGER); CREATE TABLE IF NOT EXISTS intelligence_settings(key TEXT PRIMARY KEY,value REAL); CREATE TABLE IF NOT EXISTS notification_log(key TEXT PRIMARY KEY,ts INTEGER);''')
  for col in ('brand','mpn'):
   if col not in [r[1] for r in c.execute('PRAGMA table_info(product_identity)')]:c.execute("ALTER TABLE product_identity ADD COLUMN "+col+" TEXT DEFAULT ''")
  c.executemany('INSERT OR IGNORE INTO intelligence_settings VALUES(?,?)',DEFAULTS.items())
def settings(db):
 with db() as c:return dict(c.execute('SELECT key,value FROM intelligence_settings'))
def valid_gtin(s):
 s=str(s or '')
 return s.zfill(14) if len(s) in (8,12,13,14) and s.isdigit() and sum(int(x)*(3 if i%2==0 else 1) for i,x in enumerate(reversed(s[:-1])))%10==(10-int(s[-1]))%10 else ''
def observe(db,source,sku,url,gtin,status,brand="",mpn=""):
 from services.history import identity
 with db() as c:
  c.execute("INSERT INTO product_identity(offer,gtin,status,ts,brand,mpn) SELECT id,?,?,?,?,? FROM offers20 WHERE source=? AND sku=? AND url=? ON CONFLICT(offer) DO UPDATE SET gtin=excluded.gtin,status=excluded.status,ts=excluded.ts,brand=CASE WHEN excluded.brand!='' THEN excluded.brand ELSE product_identity.brand END,mpn=CASE WHEN excluded.mpn!='' THEN excluded.mpn ELSE product_identity.mpn END",(valid_gtin(gtin),status,int(time.time()),brand,mpn,source,sku,identity(url)))
def offers(db):
 with db() as c:return [dict(r) for r in c.execute('''SELECT o.*,s.name store,s.url base,coalesce(i.gtin,'') gtin,coalesce(i.brand,'') brand,coalesce(i.mpn,'') mpn,coalesce(i.status,'Невідомо') status,coalesce(i.ts,0) observed,w.target FROM offers20 o JOIN sources s ON s.id=o.source LEFT JOIN product_identity i ON i.offer=o.id LEFT JOIN watchlist w ON w.offer=o.id WHERE NOT EXISTS(SELECT 1 FROM hidden_products h WHERE h.source=o.source AND h.sku=o.sku)''')]
def groups(db):
 from services.product_matching import group
 return group(offers(db))
def host(r):return (urlsplit(r['base']).hostname or r['base']).removeprefix('www.')
def fresh(r):return r['status']=='В наявності' and time.time()-r['observed']<DAY
def series(db,oid,days):
 cutoff=int(time.time())-days*DAY
 with db() as c:
  rows=c.execute('SELECT day,low,high,last,last_ts,n FROM daily_prices WHERE offer=? AND day>=? UNION ALL SELECT ts/86400,price,price,price,ts,1 FROM history20 WHERE offer=? AND ts>=? ORDER BY last_ts',(oid,cutoff//DAY,oid,cutoff)).fetchall()
 out={}
 for day,lo,hi,last,ts,n in rows:
  if day in out:lo=min(lo,out[day]['low']);hi=max(hi,out[day]['high']);n+=out[day]['n']
  out[day]={'day':day,'date':datetime.fromtimestamp(day*DAY,timezone.utc).strftime('%d.%m.%Y'),'low':lo,'high':hi,'price':last,'n':n}
 return list(out.values())
def resources(db, detailed=False):
 with db() as c:
  path=Path(c.execute('PRAGMA database_list').fetchone()[2]); size=sum(p.stat().st_size for p in [path,Path(str(path)+'-wal'),Path(str(path)+'-shm')] if p.exists()); disk=shutil.disk_usage(path.parent)
  tables=[]
  if detailed:
   tables=[dict(r) for r in c.execute('SELECT name,sum(pgsize) bytes FROM dbstat GROUP BY name ORDER BY bytes DESC')]
  freepages=c.execute('PRAGMA freelist_count').fetchone()[0]*c.execute('PRAGMA page_size').fetchone()[0]
  counts={t:c.execute('SELECT count(*) FROM '+t+' WHERE '+where,(int(time.time())-age*DAY,)).fetchone()[0] for t,where,age in [('events','ts<?',14),('history20','ts<?',30)]}
  samples=[dict(r) for r in c.execute('SELECT * FROM resource_samples ORDER BY ts DESC LIMIT 30')][::-1]
 try:
  import psutil
  cpu=psutil.cpu_percent(); ram=psutil.virtual_memory().percent
 except ImportError:cpu=ram=None
 return dict(path=path,size=size,free=disk.free,total=disk.total,tables=tables,freepages=freepages,counts=counts,samples=samples,cpu=cpu,ram=ram)
def backup(db):
 r=resources(db); path=r['path']; folder=path.parent/'backups';folder.mkdir(exist_ok=True); dest=folder/('prices-'+str(time.time_ns())+'.sqlite3')
 if r['free']<r['size']*2:raise RuntimeError('Недостатньо місця для резервної копії')
 with db() as src,sqlite3.connect(dest) as dst:src.backup(dst)
 return dest
def cleanup(db):
 backup(db); cutoff=(int(time.time())//DAY-30)*DAY
 with db() as c:
  c.execute('''INSERT INTO daily_prices SELECT h.offer,h.ts/86400,min(h.price),max(h.price),(SELECT price FROM history20 z WHERE z.offer=h.offer AND z.ts/86400=h.ts/86400 ORDER BY ts DESC LIMIT 1),max(h.ts),count(*) FROM history20 h WHERE h.ts<? GROUP BY h.offer,h.ts/86400 ON CONFLICT(offer,day) DO UPDATE SET low=min(low,excluded.low),high=max(high,excluded.high),last=CASE WHEN excluded.last_ts>=last_ts THEN excluded.last ELSE last END,last_ts=max(last_ts,excluded.last_ts),n=n+excluded.n''',(cutoff,))
  c.execute('DELETE FROM history20 WHERE ts<?',(cutoff,));c.execute('DELETE FROM events WHERE ts<?',(int(time.time())-14*DAY,))
def send(db,key,msg):
 token=os.getenv('TG_TOKEN');chat=os.getenv('TG_CHAT_ID');now=int(time.time())
 if not token or not chat:return False
 with db() as c:
  row=c.execute('SELECT ts FROM notification_log WHERE key=?',(key,)).fetchone()
  if row and now-row[0]<DAY:return False
 try:
  response=requests.post('https://api.telegram.org/bot'+token+'/sendMessage',json={'chat_id':chat,'text':msg},timeout=10);response.raise_for_status()
  if not response.json().get('ok'):return False
 except (requests.RequestException,ValueError):return False
 with db() as c:c.execute('INSERT OR REPLACE INTO notification_log VALUES(?,?)',(key,now))
 return True
def tick(db):
 cfg=settings(db);r=resources(db);now=int(time.time())
 with db() as c:c.execute('INSERT OR REPLACE INTO resource_samples VALUES(?,?,?)',(now//3600*3600,r['size'],r['free']));c.execute('DELETE FROM resource_samples WHERE ts<?',(now-90*DAY,))
 if not cfg['telegram']:return
 if r['size']>=cfg['db_mb']*1024**2:send(db,'db-size',f'⚠ База даних: {r["size"]/1024**2:.1f} МБ')
 if r['free']<r['total']*.1:send(db,'disk','⚠ Вільно менше 10% диска')
 from parsers.discovery import Fetcher
 from parsers.universal import parse
 def verify(o):
  try:
   items,_=parse(Fetcher().get(o['url']),o['url']);return len(items)==1 and items[0][0]==o['sku'] and items[0][3]==o['price'] and items[0][5]=='В наявності' and (not o['gtin'] or valid_gtin(items[0][4])==o['gtin'])
  except Exception:return False
 budget=10
 for key,rows in groups(db).items():
  current={}
  for o in sorted(rows,key=lambda x:x['price'],reverse=True):
   if fresh(o):current[host(o)]=o
  for o in current.values():
   others=[x['price'] for h,x in current.items() if h!=host(o) and o['gtin'] and x['gtin']==o['gtin']];ref=statistics.median(others) if others else 0
   target=o['target'] is not None and o['price']<=o['target']; deal=key.startswith('g:') and bool(o['gtin']) and len(others)+1>=cfg['stores'] and cfg['minimum']<=o['price']<=cfg['maximum'] and ref-o['price']>=cfg['saving'] and o['price']<=ref*(1-cfg['discount']/100)
   if deal:
    from services.historical import stats,assess
    h=assess(o["price"],stats(db,[o["id"]])[o["id"]])
    deal=h["discount"] is not None and h["discount"]>=20
   if not(target or deal):continue
   k=f'offer:{o["id"]}:{o["price"]}'
   with db() as c:sent=c.execute('SELECT ts FROM notification_log WHERE key=?',(k,)).fetchone()
   if sent and now-sent[0]<DAY:continue
   if budget<=0:return
   budget-=1
   if verify(o):send(db,k,f'🔥 {o["name"]}\n{o["price"]:.2f} грн\n'+(f'Медіана інших: {ref:.2f} грн\n' if deal else 'Досягнуто бажаної ціни\n')+o['url'])
