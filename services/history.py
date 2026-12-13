import time, hashlib, statistics
from urllib.parse import urlsplit, urlunsplit

def identity(url):
 p=urlsplit(url); return urlunsplit((p.scheme,p.netloc,p.path,p.query,''))
def init(db):
 with db() as c:
  c.executescript('''CREATE TABLE IF NOT EXISTS offers20(id INTEGER PRIMARY KEY,source INTEGER,sku TEXT,url TEXT,name TEXT,price REAL,ts INTEGER, UNIQUE(source,sku,url)); CREATE TABLE IF NOT EXISTS history20(offer INTEGER,ts INTEGER,price REAL,PRIMARY KEY(offer,ts)); CREATE TABLE IF NOT EXISTS signals20(offer INTEGER PRIMARY KEY,price REAL,reference REAL,ts INTEGER);''')
def record(db,source,sku,name,url,price):
 url=identity(url); now=int(time.time())
 with db() as c:
  previous=c.execute('SELECT price FROM offers20 WHERE source=? AND sku=? AND url=?',(source,sku,url)).fetchone()
  c.execute('INSERT INTO offers20(source,sku,url,name,price,ts) VALUES(?,?,?,?,?,?) ON CONFLICT(source,sku,url) DO UPDATE SET name=excluded.name,price=excluded.price,ts=excluded.ts',(source,sku,url,name,price,now))
  oid=c.execute('SELECT id FROM offers20 WHERE source=? AND sku=? AND url=?',(source,sku,url)).fetchone()[0]
  from services.historical import daily
  daily(c,oid,now,price)
  if previous is None or previous[0]!=price:c.execute('INSERT OR REPLACE INTO history20 VALUES(?,?,?)',(oid,now,price))
  return oid

def reference(db,oid,now=None):
 now=now or int(time.time())
 from services.historical import stats
 p=stats(db,[oid],now)[oid][30]
 return p['median'] if p['days']>=7 else None

def assess(db,oid,price,threshold):
 ref=reference(db,oid)
 with db() as c:
  c.execute('DELETE FROM signals20 WHERE offer=?',(oid,))
  if ref and price<=ref*(1-threshold/100):c.execute('INSERT INTO signals20 VALUES(?,?,?,?)',(oid,price,ref,int(time.time())))
 return ref
