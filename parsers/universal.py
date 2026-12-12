import math,re,json
from urllib.parse import urlsplit
from parsers.discovery import HTML,walk

def nonproduct(url):
 p=urlsplit(url).path.lower()
 return bool(re.search(r'/(info|blog|news|contacts|about|cart|checkout|search)(/|$)',p))

def parse(data,url):
 if nonproduct(url):return [],'Нетоварна сторінка'
 h=HTML();h.feed(data.decode('utf-8','replace')); out=[]; reasons=set(); host=urlsplit(url).hostname or ''
 def add(p,o,aggregate=False):
  name=p.get('name'); sku=str(p.get('sku') or url)
  if not isinstance(name,str) or not name.strip(): reasons.add('Немає назви');return
  currency=str(o.get('priceCurrency') or p.get('priceCurrency') or (h.meta.get('product:price:currency') if h.meta.get('og:type')=='product' else '') or '').strip().upper()
  if currency in ('ГРН','₴'):currency='UAH'
  if currency!='UAH':reasons.add('Валюта відсутня або не UAH');return
  try: price=float(re.sub(r'\s','',str(o.get('lowPrice' if aggregate else 'price'))).replace(',','.'))
  except (ValueError,TypeError):reasons.add('Ціна відсутня або некоректна');return
  if not math.isfinite(price) or price<=0:reasons.add('Некоректна ціна');return
  a=str(o.get('availability','')).rstrip('/').split('/')[-1].lower().replace(' ','')
  status='В наявності' if a in ('instock','limitedavailability','onlineonly') and not aggregate else 'Немає в наявності' if a in ('outofstock','soldout','discontinued','preorder','backorder') else 'Невідомо'
  if aggregate:status='Діапазон агрегатора'
  gtin=next((str(p[k]) for k in ('gtin13','gtin14','gtin12','gtin8','gtin') if p.get(k)),'')
  out.append((sku,name,url,price,gtin if re.fullmatch(r'\d{8,14}',gtin) else '',status))
 for d in h.docs:
  for p in walk(d):
   typ=p.get('@type',[]);typ=[typ] if isinstance(typ,str) else typ or []
   if 'Product' not in typ:continue
   offers=p.get('offers',[])
   for o in walk(offers):
    if 'price' in o or 'lowPrice' in o:add(p,o,'lowPrice' in o and 'price' not in o)
   if not offers:reasons.add('Немає offers')
 m=h.meta
 if not out and m.get('og:type')=='product':
  add({'name':m.get('og:title')},{'price':m.get('product:price:amount') or m.get('price'),'priceCurrency':m.get('product:price:currency') or m.get('priceCurrency'),'availability':m.get('product:availability') or m.get('availability')})
 # Aggregator prices are reference candidates only, never confirmed inventory.
 if host.removeprefix('www.') in ('hotline.ua','ek.ua','prom.ua','bigl.ua','shafa.ua','zakaz.ua'):out=[(*x[:5],'Діапазон агрегатора') for x in out]
 return list(dict.fromkeys(out)), '; '.join(sorted(reasons)) or ('Дані отримано' if out else 'Не знайдено Product/ціни у статичному HTML')
