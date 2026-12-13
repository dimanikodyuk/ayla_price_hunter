from concurrent.futures import ThreadPoolExecutor
import os,time,threading,logging
from urllib.parse import urlsplit
import requests
from defusedxml import ElementTree as ET
from core.database import db
from services import storage, sources, intelligence, quality, product_matching, historical
from services import queue as smart, sales as flash, filters as pro, history, market, anomaly
from parsers import universal
from parsers.discovery import Fetcher
lock=threading.Lock()
def progress(base,status,detail=''):
 with db() as c: c.execute('UPDATE auto_sources SET status=?,detail=? WHERE url=?',(status,detail[:1000],base))
def auto_scan():
 with db() as c: rows=c.execute('SELECT * FROM auto_sources WHERE enabled=1').fetchall()
 now=int(time.time())
 with db() as c:
  c.execute('CREATE TABLE IF NOT EXISTS scan_health(base TEXT PRIMARY KEY, ts INTEGER, failures INTEGER)')
  health={r[0]:(r[1],r[2]) for r in c.execute('SELECT * FROM scan_health')}
 with db() as c: scores={r["base"]:dict(r) for r in c.execute("SELECT * FROM quality_state")}
 threshold=quality.minimum(db)
 rows=[r for r in rows if now-scores.get(r["url"],{}).get("ts",0)>=quality.policy(scores.get(r["url"]),threshold)[0]]
 rows=[r for r in rows if now-health.get(r['url'],(0,0))[0]>=min(21600,900*2**min(5,health.get(r['url'],(0,0))[1]))]
 rows.sort(key=lambda r:health.get(r['url'],(0,0))[0])
 with ThreadPoolExecutor(max_workers=3) as pool: list(pool.map(scan_tracked,rows[:12]))
 if not storage.pause.is_set() and not storage.job["running"] and historical.guardian(db)["expand"]:sources.probe(db,limit=1)
def scan_tracked(r):
 with db() as c: state=c.execute("SELECT * FROM quality_state WHERE base=?",(r["url"],)).fetchone()
 _,budget,mode=quality.policy(state,quality.minimum(db))
 scan_one(r,budget,mode=="Карантин")
 quality.finish(db,r["url"])
 with db() as c:
  status=c.execute("SELECT status FROM auto_sources WHERE url=?",(r["url"],)).fetchone()[0]
  failed=not (status.split(" товарів")[0].isdigit() and int(status.split(" товарів")[0])>0) and not ("hotline.ua" in r["url"] and "0 помилок" in status)
  c.execute("INSERT INTO scan_health VALUES(?,?,?) ON CONFLICT(base) DO UPDATE SET ts=excluded.ts,failures=CASE WHEN excluded.failures=0 THEN 0 ELSE failures+1 END",(r["url"],int(time.time()),int(failed)))
def scan_one(r,budget=24,quarantine=False):
  f=Fetcher()
  base=r['url']; count=0; errors=0
  if storage.pause.is_set() or storage.job["running"] or not historical.guardian(db)['write']:return
  quarantine=quarantine or not historical.guardian(db)['expand']
  try:
   progress(base,'Пошук Sitemap')
   try:
    if not quarantine: flash.refresh(db,f,base)
   except Exception as e: smart.event(db,base,f'Акційні сторінки: {e}')
   pages,total=smart.queue_pages(db,f,base,budget,quarantine)
   try:
    with db() as c: last=c.execute("SELECT max(ts) FROM events WHERE source=? AND message LIKE 'Discovery:%'",(base,)).fetchone()[0]
    if not quarantine and (not last or time.time()-last>21600):
     n=smart.find_candidates(db,f,base); smart.event(db,base,f"Discovery: {n} кандидатів")
   except Exception as e: smart.event(db,base,f"Discovery: {e}")
   with db() as c:
    c.execute('INSERT OR IGNORE INTO sources(name,url) VALUES(?,?)',(base,base)); sid=c.execute('SELECT id FROM sources WHERE url=?',(base,)).fetchone()[0]
   for i,page in enumerate(pages,1):
    if storage.pause.is_set() or storage.job["running"] or not historical.guardian(db)["write"]:break
    progress(base,f'Сканування {i}/{len(pages)}; товарів {count}',page)
    started=time.monotonic()
    try:
     if universal.nonproduct(page): items,reason=[],"Нетоварна сторінка"
     else: data=f.get(page); items,reason=universal.parse(data,page)
    except Exception as e: quality.sample(db,base); errors+=1; smart.checked(db,base,page); smart.event(db,base,f"{page}: {e}"); progress(base,'Помилка сторінки',f'{page}: {e}'); logging.warning('%s: %s',page,e); continue
    smart.checked(db,base,page)
    with db() as c:
     c.execute('INSERT INTO parser_stats VALUES(?,?,1) ON CONFLICT(base,reason) DO UPDATE SET n=n+1',(base,reason))
    if not items: logging.info('%s: %s',reason,page)
    if items and 'hotline.ua' == urlsplit(base).hostname:
     market.record(db,data,page)
    # Multiple prices for the same page/SKU cannot establish seller identity.
    groups={}
    for item in items: groups.setdefault((item[0],item[2]),[]).append(item)
    items=[group[0] for group in groups.values() if len({(x[3],x[5]) for x in group})==1]
    with db() as c: known=c.execute('SELECT 1 FROM offers20 WHERE source=? AND url=? LIMIT 1',(sid,page)).fetchone()
    quality.sample(db,base,int(bool(items)),int(any(x[5]=='В наявності' for x in items)),1,int(any(intelligence.valid_gtin(x[4]) for x in items)),int(time.monotonic()-started<3),int(bool(items) and not known))
    if items: smart.promote(db,base,page)
    meta=product_matching.metadata(data) if items else {}
    for sku,name,url,p,gtin,availability in items:
     brand,mpn=meta.get((sku,name),meta.get(("",name),("","")))
     if not pro.allowed(db,sid,sku,name,p):continue
     with db() as c:
      c.execute('INSERT OR REPLACE INTO parser_observations VALUES(?,?,?,?,?,?,?)',(sid,sku,name,url,p,availability,int(time.time())))
     intelligence.observe(db,sid,sku,url,gtin,availability,brand,mpn)
     if availability!='В наявності':
      with db() as c: c.execute('DELETE FROM signals20 WHERE offer IN (SELECT id FROM offers20 WHERE source=? AND sku=? AND url=?)',(sid,sku,url))
      logging.info('%s: %s — %s грн',availability,page,p);continue
     if any(x in name.lower() for x in ('б/в','уцін','пошкод','чохол','кабель','відновлен')):continue
     if not pro.allowed(db,sid,sku,name,p):continue
     now=int(time.time()); count+=1; message=None
     oid=history.record(db,sid,sku,name,url,p)
     intelligence.observe(db,sid,sku,url,gtin,availability,brand,mpn)
     anomaly.assess(db,oid,p,name,gtin,float(os.getenv('MIN_DISCOUNT','50')))
 
   status=f'{count} товарів; {errors} помилок; {total} URL'; progress(base,status, 'Остання сторінка: '+(pages[-1] if pages else 'немає'))
   with db() as c:c.execute('UPDATE auto_sources SET status=?,cursor=?,total=? WHERE url=?',(status,r['cursor']+len(pages),total,base))
  except Exception as e:
   smart.event(db,base,str(e))
   with db() as c:c.execute('UPDATE auto_sources SET status=? WHERE url=?',(str(e)[:200],base))
def scan():
 if storage.pause.is_set() or storage.job["running"] or not lock.acquire(False): return
 try:
  if storage.pause.is_set() or storage.job["running"]:return
  g=historical.guardian(db)
  if g['warning'] and intelligence.settings(db)['telegram']:intelligence.send(db,'guardian-warning',f'⚠ БД: {g["size"]/1048576:.0f} МБ; розширення: {g["expand"]}')
  if not g['write']:return
  historical.maintain(db)
  with db() as c: sources=c.execute('SELECT * FROM sources WHERE url NOT IN (SELECT url FROM auto_sources) AND status != \'Вимкнено\'').fetchall()
  for s in sources if g["expand"] else []:
   try:
    root=ET.fromstring(Fetcher().get(s['url'])); count=0
    with db() as c:
     for o in root.findall('.//offer'):
      try:
       if o.get('available','true')!='true' or o.findtext('currencyId')!='UAH': continue
       sku=o.get('id'); name=o.findtext('name') or o.findtext('model') or ''; url=o.findtext('url') or ''; p=float(o.findtext('price') or 0)
       if not sku or not name or not url.startswith(('https://','http://')) or p<=0: continue
       if any(x in name.lower() for x in ('б/в','уцін','пошкод','чохол','кабель','відновлен')): continue
       if not pro.allowed(db,s['id'],sku,name,p):continue
       now=int(time.time()); c.execute('INSERT INTO prices VALUES(?,?,?,?,?,?)',(s['id'],sku,name,url,p,now)); count+=1
       # Feed observations remain archival until seller identity is validated.
      except (ValueError,TypeError): continue
     c.execute('UPDATE sources SET status=? WHERE id=?',(f'OK: {count} товарів',s['id']))
   except Exception as e:
    with db() as c: c.execute('UPDATE sources SET status=? WHERE id=?',(str(e)[:200],s['id']))
  auto_scan()
  intelligence.tick(db)
 finally: lock.release()
def notify(msg):
 token=os.getenv('TG_TOKEN'); chat=os.getenv('TG_CHAT_ID')
 if token and chat:
  try: requests.post(f'https://api.telegram.org/bot{token}/sendMessage',json={'chat_id':chat,'text':msg},timeout=10).raise_for_status()
  except requests.RequestException: logging.warning('Telegram notification failed')
def worker():
 while True:
  try:
   if storage.config(db)["automatic"] and time.time()-storage.job["last"]>86400 and not storage.pause.is_set():storage.submit(db,lock,"queue")
   scan()
  except Exception: logging.exception('Помилка циклу')
  time.sleep(max(60,int(os.getenv('SCAN_SECONDS','900'))))
