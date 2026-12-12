import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
class RoutesTest(unittest.TestCase):
 def test_pages(self):
  from app import create_app
  with tempfile.TemporaryDirectory() as d, patch('core.database.DB',Path(d)/'test.sqlite3'):
   app=create_app(); app.testing=True
   with app.test_client() as c:
    for path in ('/','/catalog','/findings','/stores','/sales','/market','/parser','/events','/settings'):
     with self.subTest(path=path):
      r=c.get(path); self.assertEqual(r.status_code,200);self.assertIn(b'/static/style.css',r.data)
