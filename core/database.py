import sqlite3
from pathlib import Path
from services import history, queue as smart, sales as flash, filters as pro, market
from parsers.discovery import SEEDS
DB=Path(__file__).resolve().parents[1]/'prices.sqlite3'
class Connection(sqlite3.Connection):
 def __exit__(self,*args):
  try:return super().__exit__(*args)
  finally:self.close()
def db():
 c=sqlite3.connect(DB,timeout=5,factory=Connection); c.row_factory=sqlite3.Row; c.execute("PRAGMA synchronous=NORMAL"); return c
def initialize():
 with db() as c:c.execute("PRAGMA journal_mode=WAL")
 with db() as c:
  c.executescript('''CREATE TABLE IF NOT EXISTS sources(id INTEGER PRIMARY KEY,name TEXT,url TEXT UNIQUE,status TEXT DEFAULT 'Очікування'); CREATE TABLE IF NOT EXISTS prices(source INTEGER,sku TEXT,name TEXT,url TEXT,price REAL,ts INTEGER); CREATE INDEX IF NOT EXISTS ix ON prices(source,sku,ts); CREATE TABLE IF NOT EXISTS deals(id INTEGER PRIMARY KEY,source INTEGER,sku TEXT,name TEXT,url TEXT,price REAL,reference REAL,ts INTEGER, UNIQUE(source,sku,price));''')
 with db() as c:
  c.executescript("CREATE TABLE IF NOT EXISTS auto_sources(url TEXT PRIMARY KEY,status TEXT DEFAULT 'Очікування',cursor INTEGER DEFAULT 0,total INTEGER DEFAULT 0); CREATE TABLE IF NOT EXISTS market(gtin TEXT,host TEXT,price REAL,ts INTEGER,PRIMARY KEY(gtin,host));")
  c.executemany('INSERT OR IGNORE INTO auto_sources(url) VALUES(?)',[(x,) for x in SEEDS])
 with db() as c:
  for col,typ in [('enabled','INTEGER DEFAULT 1'),('detail',"TEXT DEFAULT ''")]:
   if col not in [r[1] for r in c.execute('PRAGMA table_info(auto_sources)')]: c.execute(f'ALTER TABLE auto_sources ADD COLUMN {col} {typ}')
 history.init(db)
 smart.init(db)
 flash.init(db)
 pro.init(db)
 market.init(db)
 with db() as c:
  c.execute("CREATE TABLE IF NOT EXISTS parser_observations(source INTEGER,sku TEXT,name TEXT,url TEXT,price REAL,status TEXT,ts INTEGER,PRIMARY KEY(source,sku))")
  c.execute("CREATE TABLE IF NOT EXISTS parser_stats(base TEXT,reason TEXT,n INTEGER,PRIMARY KEY(base,reason))")

 from services import sources
 sources.init(db)

 from services import intelligence
 intelligence.init(db)

 with db() as c:
  c.executescript("CREATE TABLE IF NOT EXISTS market_hints(offer INTEGER PRIMARY KEY,reference REAL,ts INTEGER); CREATE INDEX IF NOT EXISTS perf_history_ts ON history20(ts); CREATE INDEX IF NOT EXISTS perf_offer_ts ON offers20(ts); CREATE INDEX IF NOT EXISTS perf_offer_price ON offers20(price); CREATE INDEX IF NOT EXISTS perf_queue_checked ON url_queue(checked); CREATE INDEX IF NOT EXISTS perf_observation_ts ON parser_observations(ts); CREATE INDEX IF NOT EXISTS perf_events_ts ON events(ts);")

 from services import quality
 quality.init(db)

 from services import storage
 storage.init(db)
