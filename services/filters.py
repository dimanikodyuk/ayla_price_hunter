import re,time
from services.market import DIGITAL
from urllib.parse import urlsplit

def init(db):
 with db() as c:c.executescript('''CREATE TABLE IF NOT EXISTS pro_settings(id INTEGER PRIMARY KEY CHECK(id=1),minimum REAL DEFAULT 500,digital INTEGER DEFAULT 1,category TEXT DEFAULT 'all'); INSERT OR IGNORE INTO pro_settings(id) VALUES(1); CREATE TABLE IF NOT EXISTS hidden_products(source INTEGER,sku TEXT,PRIMARY KEY(source,sku)); CREATE TABLE IF NOT EXISTS diagnostics(source INTEGER,sku TEXT,reason TEXT,ts INTEGER,PRIMARY KEY(source,sku));''')
def category(name):
 n=name.casefold()
 for k,pat in [('phones',r'смартфон|планшет|iphone'),('pc',r'ноутбук|ssd|відеокарт|видеокарт|процес[с]?ор|оператив'),('power',r'зарядн[а-яіїє]+ станц|powerbank|павербанк'),('home',r'пилосос|пылесос|кавомаш|кофемаш|телевізор|телевизор'),('gaming',r'playstation|xbox|nintendo|консол')]:
  if re.search(pat,n):return k
 return 'other'
def allowed(db,sid,sku,name,p):
 with db() as c:
  s=c.execute('SELECT * FROM pro_settings').fetchone(); hidden=c.execute('SELECT 1 FROM hidden_products WHERE source=? AND sku=?',(sid,sku)).fetchone()
 return not hidden and p>=s['minimum'] and not (s['digital'] and DIGITAL.search(name)) and (s['category']=='all' or category(name)==s['category'])
