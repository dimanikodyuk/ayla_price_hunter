import unittest
from services.product_matching import group
class Matching(unittest.TestCase):
 def row(self,i,name,gtin='',brand='',mpn=''):
  return dict(id=i,name=name,gtin=gtin,brand=brand,mpn=mpn)
 def test_bridge(self):
  self.assertEqual(len(group([self.row(1,'SSD Samsung 990 EVO Plus 1TB','123'),self.row(2,'Samsung 990 EVO Plus 1000GB')])),1)
 def test_capacity(self):
  self.assertEqual(len(group([self.row(1,'Samsung 990 EVO Plus 1TB'),self.row(2,'Samsung 990 EVO Plus 2TB')])),2)
 def test_conflict(self):
  self.assertEqual(len(group([self.row(1,'Samsung 990 EVO Plus 1TB','123'),self.row(2,'Samsung 990 EVO Plus 1TB','456'),self.row(3,'Samsung 990 EVO Plus 1TB')])),3)
 def test_mpn(self):
  self.assertEqual(len(group([self.row(1,'Samsung SSD 1TB',brand='Samsung',mpn='MZ-V9S1T0BW'),self.row(2,'Samsung накопичувач 1000GB',brand='Samsung',mpn='MZV9S1T0BW')])),1)
if __name__=='__main__':unittest.main()
