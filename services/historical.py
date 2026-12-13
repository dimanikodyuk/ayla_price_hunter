"""Bounded daily history and conservative historical discount checks."""
import time, statistics, shutil, os
from pathlib import Path
DAY=86400

def guardian(db):
 with db() as c:
  path=Path(c.execute('PRAGMA database_list').fetchone()[2]); limit=c.execute("SELECT value FROM intelligence_settings WHERE key='db_mb'").fetchone()
  reusable=c.execute('PRAGMA freelist_count').fetchone()[0]*c.execute('PRAGMA page_size').fetchone()[0]
 size=sum(p.stat().st_size for p in (path,Path(str(path)+'-wal'),Path(str(path)+'-shm')) if p.exists()); free=shutil.disk_usage(path.parent).free
 cap=max(100,float(limit[0] if limit else 1024))*1048576
 return dict(size=size,free=free,cap=cap,expand=size-reusable<cap*.88 and free>2*1024**3,write=size-reusable<cap*1.1 and free>1024**3,warning=size>=cap*.73)

def daily(c,oid,ts,p):
 c.execute('''INSERT INTO daily_prices VALUES(?,?,?,?,?,?,1) ON CONFLICT(offer,day) DO UPDATE SET low=min(low,excluded.low),high=max(high,excluded.high),last=CASE WHEN excluded.last_ts>=last_ts THEN excluded.last ELSE last END,last_ts=max(last_ts,excluded.last_ts),n=n+1''',(oid,ts//DAY,p,p,p,ts))

def stats(db,ids,now=None):
 now=int(now or time.time()); today=now//DAY; out={}
 with db() as c:
  for oid in set(ids):
   rows=c.execute('''SELECT day,min(low),max(high),max(last_ts) FROM (SELECT day,low,high,last_ts FROM daily_prices WHERE offer=? AND day>=? AND day<? UNION ALL SELECT ts/86400,price,price,ts FROM history20 WHERE offer=? AND ts>=? AND ts<?) GROUP BY day ORDER BY day''',(oid,today-365,today,oid,(today-365)*DAY,today*DAY)).fetchall()
   periods={}
   for d in (7,30,90,365):
    r=[x for x in rows if x[0]>=today-d]; periods[d]=dict(days=len(r),median=statistics.median(x[1] for x in r) if r else None,low=min((x[1] for x in r),default=None),high=max((x[2] for x in r),default=None))
   out[oid]=periods
 return out

def assess(price,periods):
 p=periods[30]; med=p['median']; result=dict(**p,discount=None,status='Недостатньо даних')
 if p['days']<7 or not med or med<=0:return result
 delta=100*(med-price)/med; result['discount']=delta
 result['status']='Історично низька ціна' if delta>=20 else 'Звичайна ціна' if abs(delta)<5 else 'Нижче історії' if delta>0 else 'Вище історії'
 if p['high']>=med*1.2 and abs(delta)<5:result['status']='Можлива попередня націнка'
 return result

def maintain(db):
 # Aggregate old detail atomically, in small batches; retain existing archival prices.
 now=int(time.time()); cutoff=(now//DAY-30)*DAY
 with db() as c:
  rows=c.execute('SELECT offer,ts,price FROM history20 WHERE ts<? ORDER BY ts LIMIT 2000',(cutoff,)).fetchall()
  for oid,ts,p in rows:daily(c,oid,ts,p)
  c.executemany('DELETE FROM history20 WHERE offer=? AND ts=?',[(r[0],r[1]) for r in rows])
  c.execute('DELETE FROM notification_log WHERE ts<?',(now-90*DAY,))
 return len(rows)
