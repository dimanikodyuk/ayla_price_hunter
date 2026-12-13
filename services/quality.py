"""Bounded rolling source quality and conservative queue maintenance."""
import time, os

def init(db):
 with db() as c:
  c.executescript('''CREATE TABLE IF NOT EXISTS quality_samples(id INTEGER PRIMARY KEY,base TEXT,ts INTEGER,valid INTEGER,available INTEGER,http_ok INTEGER,identified INTEGER,fast INTEGER,novel INTEGER); CREATE INDEX IF NOT EXISTS quality_base ON quality_samples(base,id); CREATE TABLE IF NOT EXISTS quality_state(base TEXT PRIMARY KEY,score INTEGER,n INTEGER,ts INTEGER); CREATE TABLE IF NOT EXISTS quality_config(id INTEGER PRIMARY KEY CHECK(id=1),minimum INTEGER); INSERT OR IGNORE INTO quality_config VALUES(1,50);''')

def minimum(db):
 with db() as c:return c.execute('SELECT minimum FROM quality_config WHERE id=1').fetchone()[0]

def sample(db,base,valid=0,available=0,http_ok=0,identified=0,fast=0,novel=0):
 with db() as c:c.execute('INSERT INTO quality_samples(base,ts,valid,available,http_ok,identified,fast,novel) VALUES(?,?,?,?,?,?,?,?)',(base,int(time.time()),valid,available,http_ok,identified,fast,novel))

def finish(db,base):
 with db() as c:
  c.execute('DELETE FROM quality_samples WHERE base=? AND id NOT IN (SELECT id FROM quality_samples WHERE base=? ORDER BY id DESC LIMIT 100)',(base,base))
  n,*s=c.execute('SELECT count(*),sum(valid),sum(available),sum(http_ok),sum(identified),sum(fast),sum(novel) FROM quality_samples WHERE base=?',(base,)).fetchone()
  if n:
   score=round(sum(w*x/n for w,x in zip((30,20,15,15,10,10),s)))
   c.execute('INSERT OR REPLACE INTO quality_state VALUES(?,?,?,?)',(base,score,n,int(time.time())))

def policy(state,threshold):
 if not state or state['n']<100:return 900,24,'Тестування'
 score=state['score']
 if score<threshold:return (604800 if score<30 else 86400),8,'Карантин'
 if score>=80:return 900,24,'Пріоритетний'
 if score>=65:return 1800,16,'Надійний'
 return 3600,8,'Допустимий'

def cleanup(db,apply=False):
 # Only explicit non-product paths, never known offers; bounded write transaction.
 condition="(url LIKE '%/filter/%' OR url LIKE '%/filters/%' OR url LIKE '%/blog/%' OR url LIKE '%/cart/%' OR url LIKE '%/search/%') AND priority<100 AND NOT EXISTS (SELECT 1 FROM offers20 o JOIN sources s ON s.id=o.source WHERE s.url=q.base AND o.url=q.url)"
 with db() as c:
  if apply:
   return c.execute('DELETE FROM url_queue WHERE rowid IN (SELECT q.rowid FROM url_queue q WHERE '+condition+' LIMIT 1000)').rowcount
  return c.execute('SELECT count(*) FROM (SELECT 1 FROM url_queue q WHERE '+condition+' LIMIT 1001)').fetchone()[0]
