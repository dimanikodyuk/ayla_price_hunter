import re,time,statistics,math
from urllib.parse import urlsplit,unquote
from parsers.discovery import HTML,walk
DIGITAL=re.compile(r'gift.card|game.pass|live.gold|ea.access|fut.points|ключ.активац|карт[ааи].оплат|підписк|подписк|цифров|digital.code|giftcard',re.I)
def init(db):
 with db() as c:c.executescript('CREATE TABLE IF NOT EXISTS market18_refs(url TEXT PRIMARY KEY, name TEXT, gtin TEXT, model TEXT, low REAL, high REAL, ts INTEGER); CREATE INDEX IF NOT EXISTS m18_gtin ON market18_refs(gtin,ts); CREATE INDEX IF NOT EXISTS m18_model ON market18_refs(model,ts);')
def model(name):
 return ' '.join(re.findall(r'\w+',name.casefold())) if re.search(r'\d',name) else ''
def record(db,data,url):
 h=HTML();h.feed(data.decode('utf-8','replace'))
 for d in h.docs:
  for p in walk(d):
   typ=p.get('@type'); name=p.get('name')
   if not (typ=='Product' or isinstance(typ,list) and 'Product' in typ) or not isinstance(name,str) or DIGITAL.search(name):continue
   gtin=next((str(p[k]) for k in ('gtin13','gtin14','gtin12','gtin8','gtin') if p.get(k)),'')
   if not re.fullmatch(r'\d{8,14}',gtin):gtin=''
   for o in walk(p.get('offers',[])):
    if o.get('priceCurrency')!='UAH':continue
    try:lo=float(o['lowPrice']);hi=float(o.get('highPrice',lo))
    except (KeyError,ValueError,TypeError):continue
    if not (math.isfinite(lo) and math.isfinite(hi) and 0<lo<=hi):continue
    with db() as c:c.execute('INSERT OR REPLACE INTO market18_refs VALUES(?,?,?,?,?,?,?)',(url,name,gtin,model(name),lo,hi,int(time.time())))
    return

def reference(db,name,gtin):
 m=model(name)
 with db() as c:
  rows=c.execute('SELECT low FROM market18_refs WHERE ts>? AND ((gtin!=\'\' AND gtin=?) OR (model!=\'\' AND model=? AND (gtin=\'\' OR ?=\'\' OR gtin=?)))',(int(time.time())-86400,gtin,m,gtin,gtin)).fetchall()
 return min(r[0] for r in rows) if rows else None

def bucket(url):
 p=unquote(urlsplit(url).path).lower().strip('/').split('/')
 p=[x for x in p if x not in ('ua','uk','ru','shop','products','product','catalog')]
 return p[0] if len(p)>1 else (p[0].split('-')[0] if p else '')
def diversify(urls,limit):
 groups={}
 for u in urls:
  if not DIGITAL.search(unquote(u)):groups.setdefault(bucket(u),[]).append(u)
 out=[]
 while groups and len(out)<limit:
  for k in list(groups):
   out.append(groups[k].pop(0))
   if not groups[k]:del groups[k]
   if len(out)>=limit:break
 return out
