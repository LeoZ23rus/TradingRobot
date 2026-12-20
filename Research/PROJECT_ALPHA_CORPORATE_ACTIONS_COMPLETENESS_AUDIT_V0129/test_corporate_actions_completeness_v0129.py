import tempfile, unittest
from pathlib import Path
import pandas as pd
from alpha_core39_corporate_actions_completeness_v0129 import run_audit, CORE39

class AuditTests(unittest.TestCase):
    def test_39_symbol_universe_constant(self):
        self.assertEqual(len(CORE39),39)
        self.assertEqual(len(set(CORE39)),39)

    def test_synthetic_scale_transition_is_flagged_but_not_approved(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); inp=root/"synthetic.csv"; out=root/"out"
            rows=[]
            # Two pre-transition sessions at ratio 10, then two at ratio 1.
            for sym in CORE39:
                for date,ratio in [("2026-01-05",10),("2026-01-06",10),("2026-01-07",1),("2026-01-08",1)]:
                    close=100.0; volume=1000.0; value=close*volume*ratio
                    rows.append([date,sym,close,close,close,close,volume,value])
            pd.DataFrame(rows,columns=["TRADEDATE","SECID","OPEN","HIGH","LOW","CLOSE","VOLUME","VALUE"]).to_csv(inp,index=False)
            run_audit(inp,out)
            cand=pd.read_csv(out/"scale_regime_transition_candidates_v0129.csv")
            self.assertGreaterEqual(len(cand),39)
            self.assertTrue(cand.candidate_status.str.contains("NOT_CORPORATE_ACTION_PROOF").all())
            summ=pd.read_csv(out/"core39_symbol_completeness_screen_v0129.csv")
            self.assertEqual(len(summ),39)
            j=__import__("json").loads((out/"corporate_actions_completeness_run_summary_v0129.json").read_text())
            self.assertFalse(j["source_rows_mutated"])
            self.assertEqual(j["price_splice_approvals_added"],0)
            self.assertEqual(j["volume_factor_approvals_added"],0)

    def test_invalid_bars_are_not_used_for_scale_screen(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); inp=root/"synthetic.csv"; out=root/"out"
            rows=[]
            for sym in CORE39:
                rows.append(["2026-01-05",sym,100,100,100,100,1000,100000])
                rows.append(["2026-01-06",sym,100,100,100,100,0,100000])
            pd.DataFrame(rows,columns=["TRADEDATE","SECID","OPEN","HIGH","LOW","CLOSE","VOLUME","VALUE"]).to_csv(inp,index=False)
            run_audit(inp,out)
            summ=pd.read_csv(out/"core39_symbol_completeness_screen_v0129.csv")
            self.assertTrue((summ.valid_bars==1).all())
            self.assertTrue((summ.invalid_or_unusable_rows==1).all())

if __name__=="__main__": unittest.main(verbosity=2)
