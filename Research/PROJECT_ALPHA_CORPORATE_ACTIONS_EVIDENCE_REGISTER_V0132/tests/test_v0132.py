import csv, tempfile, unittest
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"src"))
from build_corporate_actions_evidence_register_v0132 import run

class EvidenceRegisterTests(unittest.TestCase):
    def setUp(self):
        self.tmp=Path(tempfile.mkdtemp())
        self.inp=self.tmp/"input"; self.inp.mkdir()
        def write(name, headers, rows):
            with (self.inp/name).open("w",newline="",encoding="utf-8") as f:
                w=csv.DictWriter(f,fieldnames=headers); w.writeheader(); w.writerows(rows)
        syms=[("GMKN","2024-04-08","100.0"),("PLZL","2025-03-27","10.0"),("T","2026-04-17","10.0"),("TRNFP","2024-02-21","100.0"),("VTBR","2024-07-15","0.0002")]
        write("known_action_seed_registry_v0129.csv",["symbol","action_date","share_unit_factor_after_over_before"],[dict(symbol=s,action_date=d,share_unit_factor_after_over_before=f) for s,d,f in syms])
        write("scale_regime_transition_candidates_v0129.csv",["symbol","transition_date"],[dict(symbol=s,transition_date=d) for s,d,f in syms])
        write("corporate_action_coverage_status_v0129.csv",["symbol"],[{"symbol":f"S{i}"} for i in range(39)])
        write("security_id_lineage_carryforward_v0129.csv",["core39_symbol"],[{"core39_symbol":"SBER"}])
        self.evidence=Path(__file__).resolve().parents[1]/"evidence"/"primary_source_event_evidence_v0132.csv"
    def test_valid_inputs_pass(self):
        result=run(self.inp,self.evidence,self.tmp/"out")
        self.assertEqual(result["primary_source_confirmed_events"],5)
        self.assertEqual(result["price_adjustments_applied"],0)
    def test_missing_coverage_row_fails(self):
        p=self.inp/"corporate_action_coverage_status_v0129.csv"
        rows=list(csv.DictReader(p.open(encoding="utf-8")))
        with p.open("w",newline="",encoding="utf-8") as f:
            w=csv.DictWriter(f,fieldnames=["symbol"]);w.writeheader();w.writerows(rows[:-1])
        with self.assertRaises(ValueError): run(self.inp,self.evidence,self.tmp/"out")
    def test_adjustment_gate_cannot_be_opened(self):
        rows=list(csv.DictReader(self.evidence.open(encoding="utf-8-sig")))
        rows[0]["historical_price_adjustment_gate"]="APPROVED"
        bad=self.tmp/"bad.csv"
        with bad.open("w",newline="",encoding="utf-8") as f:
            w=csv.DictWriter(f,fieldnames=rows[0].keys());w.writeheader();w.writerows(rows)
        with self.assertRaises(ValueError): run(self.inp,bad,self.tmp/"out")
    def test_event_date_mismatch_fails(self):
        p=self.inp/"scale_regime_transition_candidates_v0129.csv"
        rows=list(csv.DictReader(p.open(encoding="utf-8")))
        rows[0]["transition_date"]="2024-04-09"
        with p.open("w",newline="",encoding="utf-8") as f:
            w=csv.DictWriter(f,fieldnames=rows[0].keys());w.writeheader();w.writerows(rows)
        with self.assertRaises(ValueError): run(self.inp,self.evidence,self.tmp/"out")
    def test_source_overlay_has_five_events(self):
        rows=list(csv.DictReader(self.evidence.open(encoding="utf-8-sig")))
        self.assertEqual(len(rows),5)
        self.assertEqual(sum(r["action_type"]=="CONSOLIDATION" for r in rows),1)

if __name__=="__main__": unittest.main()
