"""Conservative indexed matching. No fuzzy-only merges."""
import re, unicodedata
from collections import defaultdict

def norm(s):
 s=unicodedata.normalize('NFKC',str(s or '')).casefold()
 s=re.sub(r'(\d+)\s*(?:тб|tb)\b',lambda m:str(int(m[1])*1000)+'gb',s)
 s=re.sub(r'(\d+)\s*(?:гб|gb)\b',r'\1gb',s)
 return ' '.join(re.findall(r'\w+',s))

def title_key(s):
 s=norm(s)
 s=re.sub(r'\b(?:ssd|накопичувач|накопитель|смартфон|телефон|ноутбук|laptop|smartphone)\b',' ',s)
 return ' '.join(s.split())

def code(s):
 s=re.sub(r'[^a-z0-9]','',str(s or '').lower())
 return s if len(s)>=5 and re.search('[a-z]',s) and re.search('[0-9]',s) else ''

def keys(r):
 n=title_key(r['name']); b=norm(r.get('brand')); m=code(r.get('mpn'))
 if b and m: yield 'm:'+b+':'+m
 if re.search(r'\d',n) and len(n.split())>=3:yield 'n:'+n

def variants(r):
 n=norm(r['name']); return set(re.findall(r'\b\d+gb\b',n))

def group(rows):
 # GTIN anchors first; ambiguous aliases never bridge conflicting groups.
 groups={}; aliases=defaultdict(set)
 for r in rows:
  if r['gtin']:
   k='g:'+r['gtin'];groups.setdefault(k,[]).append(r)
   for a in keys(r):aliases[a].add(k)
 for r in rows:
  if r['gtin']:continue
  ks=list(keys(r)); candidates=set().union(*(aliases[a] for a in ks)) if ks else set()
  k=next(iter(candidates)) if len(candidates)==1 else (ks[0] if ks and not candidates else 'o:'+str(r['id']))
  if k in groups and any(variants(r) and variants(x) and variants(r)!=variants(x) for x in groups[k]):k='o:'+str(r['id'])
  groups.setdefault(k,[]).append(r)
  # Do not propagate provisional aliases into GTIN anchors.
  if not k.startswith('g:'):
   for a in ks:aliases[a].add(k)
 return groups

def metadata(data):
 from parsers.discovery import HTML,walk
 h=HTML();h.feed(data.decode('utf-8','replace')); out={}
 for doc in h.docs:
  for p in walk(doc):
   t=p.get('@type',[]);t=[t] if isinstance(t,str) else t or []
   if 'Product' not in t:continue
   b=p.get('brand','');b=b.get('name','') if isinstance(b,dict) else b
   if not isinstance(b,str):b=''
   m=p.get('mpn','');m=str(m) if isinstance(m,(str,int)) else ''
   if p.get('name'):out[(str(p.get('sku') or ''),str(p['name']))]=(b[:120],m[:120])
 return out
