import time, re, logging, os
from services import market, sources, storage
from services.localization import lang_rank
from urllib.parse import urlsplit, urljoin
from parsers.discovery import HTML, safe, rank_url, discover

PRIORITY=re.compile(r'iphone|smartphone|smartfon|noutbuk|laptop|videokart|ssd|playstation|xbox|nintendo|powerbank|power-station|robot|navush|headphone|smartwatch|заряд|смартфон|ноутбук',re.I)
def init(db):
 with db() as c:
  c.executescript('''CREATE TABLE IF NOT EXISTS url_queue(base TEXT,url TEXT,priority INTEGER DEFAULT 0,checked INTEGER DEFAULT 0,PRIMARY KEY(base,url)); CREATE INDEX IF NOT EXISTS queue_order ON url_queue(base,checked,priority); CREATE TABLE IF NOT EXISTS discovery_state(base TEXT PRIMARY KEY, refreshed INTEGER); CREATE TABLE IF NOT EXISTS candidates(url TEXT PRIMARY KEY, origin TEXT, found INTEGER); CREATE TABLE IF NOT EXISTS events(ts INTEGER,source TEXT,message TEXT);''')
def event(db,base,msg):
 with db() as c:
  c.execute('INSERT INTO events VALUES(?,?,?)',(int(time.time()),base,str(msg)[:1000])); c.execute('DELETE FROM events WHERE rowid NOT IN (SELECT rowid FROM events ORDER BY rowid DESC LIMIT 2000)')
def admissible(url):
 p=urlsplit(url)
 return p.scheme=='https' and not p.query and not p.fragment and not re.search(r'/(?:filter|filters|blog|news|help|faq|login|cart|search)(?:/|$)',p.path,re.I)
def queue_pages(db,f,base,budget=24,quarantine=False):
 now=int(time.time())
 with db() as c: state=c.execute('SELECT refreshed FROM discovery_state WHERE base=?',(base,)).fetchone()
 if not quarantine and (not state or now-state[0]>86400):
  pages,total=discover(f,base,all_pages=True)
  pages=[u for u in pages if admissible(u)]
  cap=storage.cap(db,base)
  with db() as c: existing=c.execute("SELECT count(*) FROM url_queue WHERE base=?",(base,)).fetchone()[0]
  pages=pages[:max(0,cap-existing)]
  from itertools import islice
  entries=iter((base,u,10*bool(PRIORITY.search(u))+2-rank_url(u)+3*(lang_rank(u)==0)) for u in pages)
  while batch:=list(islice(entries,500)):
   from services.historical import guardian
   if storage.pause.is_set() or storage.job["running"] or not guardian(db)["expand"]:break
   with db() as c:
    c.execute('BEGIN IMMEDIATE')
    room=max(0,storage.config(db)['total']-c.execute('SELECT count(*) FROM url_queue').fetchone()[0])
    c.executemany('INSERT OR IGNORE INTO url_queue(base,url,priority) VALUES(?,?,?)',batch[:room])
   if room<len(batch):break
  with db() as c:c.execute('INSERT OR REPLACE INTO discovery_state VALUES(?,?)',(base,now))
 with db() as c:
  rows=c.execute('SELECT url FROM url_queue WHERE base=? AND checked<? AND priority>=100 ORDER BY checked LIMIT 8',(base,now-900)).fetchall(); rows+=c.execute('SELECT url FROM url_queue WHERE base=? AND checked<? AND priority<100 ORDER BY (checked=0) DESC, priority DESC, checked LIMIT ?',(base,now-3600,240)).fetchall(); total=c.execute('SELECT count(*) FROM url_queue WHERE base=?',(base,)).fetchone()[0]
 with db() as c: known=[r[0] for r in c.execute("SELECT url FROM url_queue WHERE base=? AND priority>=100 AND checked<? ORDER BY checked LIMIT ?",(base,now-900,max(1,budget//2)))]
 from services.historical import guardian
 if not guardian(db)["expand"]:
  with db() as c:return [r[0] for r in c.execute("SELECT url FROM url_queue WHERE base=? AND priority>=100 AND checked<? ORDER BY checked LIMIT ?",(base,now-3600,budget))],total
 return (known+market.diversify([r[0] for r in rows if r[0] not in known],budget-len(known)))[:budget],total

def promote(db,base,url):
 with db() as c:c.execute("UPDATE url_queue SET priority=100 WHERE base=? AND url=?",(base,url))

def checked(db,base,url):
 with db() as c:c.execute('UPDATE url_queue SET checked=? WHERE base=? AND url=?',(int(time.time()),base,url))

def find_candidates(db,f,base):
 # Public outbound links, candidates only; never auto-enable unverified domains.
 h=HTML(); h.feed(f.get(base).decode('utf-8','replace')); found=set()
 for link in h.links:
  p=urlsplit(urljoin(base,link)); host=p.hostname or ''
  if not sources.eligible('https://'+host) or sources.root(host)==sources.root(urlsplit(base).hostname or ''):continue
  if any(x in host for x in ('facebook','instagram','google','youtube','gov.ua')):continue
  found.add('https://'+host)
 with db() as c:
  c.executemany('INSERT OR IGNORE INTO candidates VALUES(?,?,?)',((u,base,int(time.time())) for u in sorted(found)[:100]))
 return len(found)
