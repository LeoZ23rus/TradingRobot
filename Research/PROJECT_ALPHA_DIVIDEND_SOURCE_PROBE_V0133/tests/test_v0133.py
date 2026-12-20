import importlib.util, unittest
from pathlib import Path
P=Path(__file__).resolve().parents[1]/"src"/"probe_moex_dividends_v0133.py"
s=importlib.util.spec_from_file_location("probe",P); m=importlib.util.module_from_spec(s); s.loader.exec_module(m)
class Tests(unittest.TestCase):
 def test_39_unique_symbols(self): self.assertEqual(len(m.CORE39),39); self.assertEqual(len(set(m.CORE39)),39)
 def test_endpoint_template(self): self.assertIn("{secid}",m.BASE); self.assertTrue(m.BASE.startswith("https://iss.moex.com/iss/"))
 def test_status_not_zero_imputation(self):
  self.assertNotIn("dividend_amount",m.fetch.__annotations__)
  self.assertIn("dividends.json",m.BASE)
if __name__=="__main__": unittest.main()
