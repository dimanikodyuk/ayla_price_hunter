"""Bounded onboarding of public Ukrainian retail sources."""
import time, json
from pathlib import Path
from urllib.parse import urlsplit
# Curated starting candidates, not verified live.
HOSTS='brain.com.ua itbox.ua telemart.ua elmir.ua stylus.ua citrus.ua touch.com.ua yabluka.ua jabko.ua istore.ua ispace.ua apple-room.ua mta.ua kts.ua foxtrot.com.ua f.ua fotos.ua foto.ua photomag.com.ua wookie.com.ua can.ua portativ.ua soundmag.ua muzikant.ua musicmarket.by avic.ua click.ua lucky-link.kiev.ua compx.ua artline.ua can.ua moyo.ua vencon.ua teploradost.com.ua 220volt.com.ua electro-market.com.ua electrica-shop.com.ua voltmarket.ua akbplus.com.ua motoblok.biz storgom.ua dnipro-m.ua instrumentarium.ua masteram.com.ua rozetka.com.ua allo.ua comfy.ua epicentrk.ua hotline.ua ek.ua maudau.com.ua makeup.com.ua eva.ua watsons.ua pampik.com bi.ua antoshka.ua budynok-igrashok.ua book-ye.com.ua yakaboo.ua book24.ua veloplaneta.ua velosklad.com.ua sportmaster.ua megasport.ua intertop.ua answear.ua md-fashion.com.ua bags.ua exist.ua dok.ua avto.pro shina.ua infoshina.com.ua prokoleso.ua rezina.cc'.split()
HOSTS=[h for h in dict.fromkeys(HOSTS) if h.endswith('.ua')]
def root(host):
 p=host.lower().removeprefix('www.').split('.')
 return '.'.join(p[-3:] if len(p)>2 and '.'.join(p[-2:]) in ('com.ua','kiev.ua','net.ua','org.ua','in.ua') else p[-2:])
def eligible(url):
 p=urlsplit(url); h=p.hostname or ''
 return p.scheme=='https' and h.endswith('.ua') and h.removeprefix('www.')==root(h) and not any(x in h for x in ('gov.ua','edu.ua','facebook','google'))
def registry():
 return json.loads(Path(__file__).with_name('source_registry.json').read_text(encoding='utf-8'))
def init(db):
 with db() as c:
  c.execute('CREATE TABLE IF NOT EXISTS source_trials(url TEXT PRIMARY KEY, ts INTEGER, result TEXT)')
  c.execute('CREATE TABLE IF NOT EXISTS source_registry(url TEXT PRIMARY KEY, status TEXT, checked INTEGER, priced INTEGER, available INTEGER, ambiguous INTEGER, aggregate INTEGER)')
  c.execute('CREATE TABLE IF NOT EXISTS source_migrations(name TEXT PRIMARY KEY)')
  if not c.execute("SELECT 1 FROM source_migrations WHERE name='tested_sources'").fetchone():
   for item in registry():
    url=item['source']; status=item['status']
    c.execute('INSERT OR REPLACE INTO source_registry VALUES(?,?,?,?,?,?,?)',tuple(item[k] for k in ('source','status','checked','priced','available','ambiguous','aggregate')))
    existing_urls={root(urlsplit(x[0]).hostname or '') for x in c.execute('SELECT url FROM auto_sources')}
    if status=='PASS' and root(urlsplit(url).hostname or '') not in existing_urls:
     c.execute('INSERT OR IGNORE INTO auto_sources(url) VALUES(?)',(url,))
    elif status in ('PARTIAL','REFERENCE_ONLY','NO_DATA') and eligible(url) and root(urlsplit(url).hostname or '') not in existing_urls:
     c.execute('INSERT OR IGNORE INTO candidates VALUES(?,?,?)',(url,'Тест джерел',int(time.time())))
    if status in ('BLOCKED','ERROR'):
     c.execute('INSERT OR IGNORE INTO source_trials VALUES(?,?,?)',(url,int(time.time()),status))
   c.execute("INSERT INTO source_migrations VALUES('tested_sources')")
  existing={root(urlsplit(r[0]).hostname or '') for r in c.execute('SELECT url FROM auto_sources')}
  c.executemany('INSERT OR IGNORE INTO candidates VALUES(?,?,?)', [('https://'+h,'Початковий каталог',int(time.time())) for h in HOSTS if root(h) not in existing])
  for r in c.execute('SELECT url FROM candidates').fetchall():
   if not eligible(r[0]) or root(urlsplit(r[0]).hostname or '') in existing:c.execute('DELETE FROM candidates WHERE url=?',(r[0],))
def probe(db,limit=2):
 from parsers.discovery import Fetcher,discover
 from parsers.universal import parse,nonproduct
 with db() as c: rows=c.execute('SELECT c.url FROM candidates c LEFT JOIN source_trials t ON t.url=c.url WHERE t.ts IS NULL OR t.ts<? ORDER BY coalesce(t.ts,0),c.found LIMIT ?',(int(time.time())-86400,limit)).fetchall()
 for row in rows:
  url=row[0]; result='Не підтверджено товарні ціни'
  try:
   f=Fetcher(); pages,_=discover(f,url,all_pages=True); confirmed=0
   for page in [p for p in pages if not nonproduct(p)][:4]:
    try: items,_=parse(f.get(page),page)
    except Exception:continue
    if len(items)==1 and items[0][5]=='В наявності':
     confirmed+=1
     if confirmed<2:continue
     with db() as c:
      c.execute('INSERT OR IGNORE INTO auto_sources(url) VALUES(?)',(url,));c.execute('DELETE FROM candidates WHERE url=?',(url,))
     result='Підтверджено товар; додано';break
  except Exception as e:result=str(e)[:200]
  with db() as c:c.execute('INSERT OR REPLACE INTO source_trials VALUES(?,?,?)',(url,int(time.time()),result))
