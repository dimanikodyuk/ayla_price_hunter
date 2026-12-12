"""Bounded public sitemap/JSON-LD discovery; no CAPTCHA bypass."""
import json, re, time, ipaddress, socket, gzip
from collections import defaultdict
from urllib.parse import urlsplit, urljoin
from urllib.robotparser import RobotFileParser
from html.parser import HTMLParser
from services.localization import lang_rank
import requests
from defusedxml import ElementTree as ET
SEEDS=['https://rozetka.com.ua','https://comfy.ua','https://www.foxtrot.com.ua','https://www.moyo.ua','https://allo.ua','https://epicentrk.ua','https://hotline.ua','https://ek.ua']
UA='AylaPriceHunter/1.5'
class HTML(HTMLParser):
 def __init__(self): super().__init__(); self.active=False; self.buf=''; self.docs=[]; self.links=[]; self.meta={}
 def handle_starttag(self,t,a):
  a=dict(a)
  if t=='script' and a.get('type')=='application/ld+json': self.active=True; self.buf=''
  if t=='meta' and a.get('content'): self.meta[a.get('property') or a.get('itemprop') or a.get('name')]=a['content']
  if t=='a' and a.get('href'): self.links.append(a['href'])
 def handle_data(self,d):
  if self.active:self.buf+=d
 def handle_endtag(self,t):
  if t=='script' and self.active:
   self.active=False
   try:self.docs.append(json.loads(self.buf))
   except ValueError:pass

def safe(url):
 p=urlsplit(url)
 if p.scheme!='https' or not p.hostname or p.username or p.password or p.port not in (None,443):raise ValueError('Недозволена адреса')
 if not all(ipaddress.ip_address(x[4][0]).is_global for x in socket.getaddrinfo(p.hostname,443)):raise ValueError('Приватна адреса')
 return url
class Fetcher:
 def __init__(self):self.rules={};self.last={};self.session=requests.Session();self.session.trust_env=False
 def raw(self,url,depth=0):
  if depth>4: raise ValueError("Забагато перенаправлень")
  safe(url); host=urlsplit(url).netloc; time.sleep(max(0,2-(time.monotonic()-self.last.get(host,0))));self.last[host]=time.monotonic()
  with self.session.get(url,headers={'User-Agent':UA,'Accept-Language':'uk-UA,uk;q=0.9,en;q=0.5'},timeout=(5,12),allow_redirects=False,stream=True) as r:
   if r.status_code in (301,302,303,307,308):
    target=urljoin(url,r.headers.get('Location','')); safe(target)
    if urlsplit(url).path=='/robots.txt':
     if urlsplit(target).path!='/robots.txt': raise ValueError('robots redirect rejected')
    else:
     if not self.robots(target).can_fetch(UA,target): raise ValueError('robots.txt забороняє redirect')
    return self.raw(target,depth+1)
   if r.status_code!=200:raise ValueError(f'HTTP {r.status_code}')
   data=bytearray()
   for chunk in r.iter_content(65536):
    data.extend(chunk)
    if len(data)>(32_000_000 if 'sitemap' in url.lower() or url.endswith(('.xml','.gz','.txt')) else 8_000_000):raise ValueError('Ліміт розміру')
   return bytes(data)
 def robots(self,url):
  p=urlsplit(url);base=f'{p.scheme}://{p.netloc}'
  if base not in self.rules:
   rp=RobotFileParser();rp.parse(self.raw(base+'/robots.txt').decode('utf-8','replace').splitlines());self.rules[base]=rp
  return self.rules[base]
 def get(self,url):
  rp=self.robots(url)
  if not rp.can_fetch(UA,url):raise ValueError('robots.txt забороняє')
  delay=rp.crawl_delay(UA) or rp.crawl_delay('*') or 2;host=urlsplit(url).netloc;time.sleep(max(0,delay-(time.monotonic()-self.last.get(host,0))))
  return self.raw(url)

def walk(x):
 if isinstance(x,dict):
  yield x
  for v in x.values():yield from walk(v)
 elif isinstance(x,list):
  for v in x:yield from walk(v)
def products(data,url):
 h=HTML();h.feed(data.decode('utf-8','replace'))
 for d in h.docs:
  for p in walk(d):
   if 'Product' not in ([p.get('@type')] if isinstance(p.get('@type'),str) else p.get('@type') or []):continue
   for o in walk(p.get('offers',[])):
    if str(o.get('priceCurrency') or p.get('priceCurrency') or '').upper()!='UAH' or str(o.get('availability','')).rstrip('/').split('/')[-1].lower()!='instock':continue
    try:price=float(str(o['price']).replace(' ','').replace('\u00a0','').replace(',','.'))
    except (KeyError,ValueError,TypeError):continue
    name=p.get('name'); gtin=next((str(p[k]) for k in ('gtin13','gtin14','gtin12','gtin8','gtin') if p.get(k)), '')
    if name and price>0:yield (str(p.get('sku') or url),str(name),url,price,gtin if re.fullmatch(r'\d{8,14}',gtin) else '')
 # Fallback: explicit product metadata only, not category minimum prices.
 m=h.meta
 if m.get('og:type')=='product' and m.get('product:price:currency')=='UAH' and m.get('product:availability','').lower() in ('in stock','instock','https://schema.org/instock'):
  try:
   price=float(m['product:price:amount']); name=m['og:title']
   if price>0 and name: yield (url,name,url,price,'')
  except (KeyError,ValueError): pass

def rank_url(url):
 path=urlsplit(url).path.lower()
 if re.search(r'/p\d+/?$|/p/|/product[s]?/[^/]+|/[^/]+-p\d+|/shop/[^/]+\.html$',path): return 0
 if re.search(r'/\d{5,}/?$|\.html$',path): return 1
 return 2

def discover(f,base,offset=0,all_pages=False):
 rp=f.robots(base); queue=[u.strip() for u in (rp.site_maps() or [base+'/sitemap.xml'])];seen=set();pages=[]
 while queue and len(seen)<8:
  u=queue.pop(0).strip()
  if re.search(r'(?:image|video|filter|region)',urlsplit(u).path,re.I):continue
  if u in seen or urlsplit(u).hostname!=urlsplit(base).hostname:continue
  seen.add(u)
  try:
   data=f.get(u)
   if data[:2]==b'\x1f\x8b':
    import io
    with gzip.GzipFile(fileobj=io.BytesIO(data)) as z: data=z.read(32_000_001)
    if len(data)>32_000_000: raise ValueError('Ліміт sitemap')
   if u.endswith('.txt'):
    pages.extend(x.strip() for x in data.decode('utf-8','replace').splitlines() if urlsplit(x.strip()).hostname==urlsplit(base).hostname and x.strip().startswith('https://'))
    continue
   root=ET.fromstring(data)
  except Exception as e: print('Sitemap',u,str(e),flush=True);continue
  locs=[e.text.strip() for node in root for e in node if e.tag.split('}')[-1]=='loc' and e.text]
  if root.tag.endswith('sitemapindex'):queue.extend(sorted(locs,key=lambda x:('product' not in x.lower(),x)))
  else:pages.extend(x for x in locs if urlsplit(x).hostname==urlsplit(base).hostname)
 if not pages:
  h=HTML();h.feed(f.get(base).decode('utf-8','replace'));pages=[urljoin(base,x) for x in h.links if urlsplit(urljoin(base,x)).hostname==urlsplit(base).hostname]
 pages=sorted(dict.fromkeys(pages),key=lambda u:(lang_rank(u),rank_url(u)));
 if all_pages: return pages,len(pages)
 return (pages[offset%len(pages):][:12] if pages else []),len(pages)
