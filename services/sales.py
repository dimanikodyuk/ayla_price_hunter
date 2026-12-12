"""Discover public sale links and prioritize their product links."""
import re,time
from urllib.parse import urljoin,urlsplit,urldefrag
from parsers.discovery import HTML,rank_url
from services.localization import lang_rank
SALE=re.compile(r'(?:^|[/_-])(sale|sales|promo|promotions|action|actions|akcii|aktsii|aktsiyi|akciyi|rozprodazh|discounts|clearance|акції|розпродаж)(?:[/_?\-.]|$)',re.I)
def init(db):
 with db() as c:c.execute('CREATE TABLE IF NOT EXISTS flash_state(base TEXT PRIMARY KEY, refreshed INTEGER, detail TEXT)')
def refresh(db,f,base):
 now=int(time.time())
 with db() as c: row=c.execute('SELECT refreshed FROM flash_state WHERE base=?',(base,)).fetchone()
 if row and now-row[0]<900:return 0
 host=urlsplit(base).hostname
 def links(url):
  h=HTML();h.feed(f.get(url).decode('utf-8','replace'))
  out=set()
  for x in h.links:
   u=urldefrag(urljoin(url,x))[0]; p=urlsplit(u)
   if p.scheme=='https' and p.hostname==host and not p.query and lang_rank(u)!=2:out.add(u)
  return sorted(out,key=lambda u:(lang_rank(u),u))
 sales=[u for u in links(base) if SALE.search(urlsplit(u).path)][:3]; found=set(); errors=[]
 for u in sales:
  try:found.update(x for x in links(u) if rank_url(x)<2)
  except Exception as e:errors.append(str(e))
 with db() as c:
  c.executemany('INSERT INTO url_queue(base,url,priority) VALUES(?,?,100) ON CONFLICT(base,url) DO UPDATE SET priority=max(priority,100)',((base,u) for u in sorted(found)[:200]))
  c.execute('INSERT OR REPLACE INTO flash_state VALUES(?,?,?)',(base,now,f'Акційні сторінки: {len(sales)}; товарні URL: {len(found)}; помилки: {len(errors)}'))
 return len(found)
