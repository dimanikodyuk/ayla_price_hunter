import sqlite3,tempfile,unittest
from pathlib import Path
from services import history
class HistoryTest(unittest.TestCase):
 def test_separate_urls(self):
  with tempfile.TemporaryDirectory() as d:
   def db(): return sqlite3.connect(Path(d)/'test.sqlite3')
   history.init(db)
   a=history.record(db,1,'sku','Test','https://example.com/a',5000)
   b=history.record(db,1,'sku','Test','https://example.com/b',11000)
   self.assertNotEqual(a,b)
   with db() as c:self.assertEqual(c.execute('SELECT count(*) FROM history20').fetchone()[0],2)
