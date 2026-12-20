#!/usr/bin/env python3
# Independent QA for CORE39 Session-Aware M5 Research Dataset v0.6
from __future__ import annotations
import argparse, csv, hashlib, json, re, sys
from pathlib import Path
from datetime import datetime, time

VERSION = "0.6"

def sha256(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):
            h.update(chunk)
    return h.hexdigest()

def norm_header(x):
    return re.sub(r"[^a-z0-9а-яё]+","",str(x).strip().lower().replace("ё","е"))

def read_csv(path):
    path=Path(path)
    for enc in ("utf-8-sig","cp1251"):
        try:
            with path.open("r",encoding=enc,newline="") as f:
                sample=f.read(16000); f.seek(0)
                counts={d:sum(line.count(d) for line in sample.splitlines()[:8]) for d in (";",",","\t","|")}
                delim=max(counts,key=counts.get)
                reader=csv.DictReader(f,delimiter=delim)
                if not reader.fieldnames: raise ValueError("header missing")
                headers=[str(x).replace("\ufeff","").strip() for x in reader.fieldnames]
                rows=[]
                for row in reader:
                    if row is None or not any(str(v or "").strip() for v in row.values()):
                        continue
                    rows.append({str(k).replace("\ufeff","").strip(): (v or "").strip()
                                 for k,v in row.items() if k is not None})
                return headers,rows
        except UnicodeDecodeError:
            continue
    raise ValueError(f"Cannot read CSV {path}")

def self_test():
    def classify(ct, hhmm):
        h,m=map(int,hhmm.split(":"))
        t=time(h,m)
        if ct=="WEEKDAY_NORMAL":
            if time(6,50)<=t<time(7,0): return "WEEKDAY_UDS_OPENING_AUCTION"
            if time(7,0)<=t<time(9,0): return "WEEKDAY_UDS_CONTINUOUS"
            if time(9,0)<=t<time(18,55): return "WEEKDAY_MAIN_CONTINUOUS"
            if time(18,55)<=t<time(19,0): return "WEEKDAY_CLOSING_AUCTION"
            if time(19,0)<=t<time(23,50): return "WEEKDAY_VDS_CONTINUOUS"
        if ct in ("WEEKEND_DSVS","HOLIDAY_DSVS"):
            if time(9,50)<=t<time(10,0): return "DSVS_OPENING_AUCTION"
            if time(10,0)<=t<time(19,0): return "DSVS_CONTINUOUS"
        return "UNCLASSIFIED"
    cases=[
        ("WEEKDAY_NORMAL","06:55","WEEKDAY_UDS_OPENING_AUCTION"),
        ("WEEKDAY_NORMAL","07:00","WEEKDAY_UDS_CONTINUOUS"),
        ("WEEKDAY_NORMAL","09:00","WEEKDAY_MAIN_CONTINUOUS"),
        ("WEEKDAY_NORMAL","18:55","WEEKDAY_CLOSING_AUCTION"),
        ("WEEKDAY_NORMAL","19:00","WEEKDAY_VDS_CONTINUOUS"),
        ("WEEKEND_DSVS","09:55","DSVS_OPENING_AUCTION"),
        ("HOLIDAY_DSVS","10:00","DSVS_CONTINUOUS"),
    ]
    for ct,t,e in cases:
        if classify(ct,t)!=e: raise AssertionError((ct,t,classify(ct,t),e))
    print("QA SELF-TEST: PASSED")
    print("No project files read or written.")

def run(output:Path):
    output=Path(output)
    meta_path=output/"core39_session_m5_meta_v06.json"
    if not meta_path.exists(): raise FileNotFoundError(meta_path)
    meta=json.loads(meta_path.read_text(encoding="utf-8"))
    checks=[]
    def check(name,ok,detail=""):
        checks.append((name,bool(ok),detail))
        print(f"{'PASS' if ok else 'FAIL'} | {name}" + (f" | {detail}" if detail else ""))
    check("metadata_version",meta.get("version")=="0.6",str(meta.get("version")))
    check("symbols_39",meta.get("symbols")==39,str(meta.get("symbols")))
    check("calendar_dates_86",meta.get("calendar_dates")==86,str(meta.get("calendar_dates")))
    check("pair_count_3354",meta.get("expected_symbol_date_pairs")==3354,str(meta.get("expected_symbol_date_pairs")))
    check("source_m5_rows_expected",meta.get("input_m5_rows")==595852,str(meta.get("input_m5_rows")))
    check("partial_policy_rows_expected",meta.get("input_partial_policy_rows")==84886,str(meta.get("input_partial_policy_rows")))
    check("complete_partial_reconcile",
          meta.get("m5_complete_rows")==510966 and meta.get("m5_partial_rows")==84886,
          f"complete={meta.get('m5_complete_rows')}; partial={meta.get('m5_partial_rows')}")
    check("source_hashes_unchanged_meta",meta.get("source_hashes_unchanged") is True,
          str(meta.get("source_hashes_unchanged")))

    all_path=output/"core39_m5_all_classified_v06.csv"
    h,reader=read_csv(all_path)
    symcol=meta["m5_symbol_column"]; dtcol=meta["m5_datetime_column"]
    required=[symcol,dtcol,"calendar_type","session_class_v06","m5_quality_v06",
              "strict_weekday_main_candidate_v06","sensitivity_uds_candidate_v06",
              "sensitivity_vds_candidate_v06","sensitivity_dsvs_candidate_v06",
              "eligibility_pair_status_v06","allow_morning_session","allow_evening_session",
              "allow_weekend_session"]
    for c in required:
        if c not in h: raise ValueError(f"Missing classified column: {c}")
    keys=set()
    expected_review_keys=set()
    expected_candidate_keys={"main":set(),"uds":set(),"vds":set(),"dsvs":set()}
    classes={}
    counts={"partial":0,"complete":0,"main":0,"uds":0,"vds":0,"dsvs":0,"unclassified":0}
    symbols=set(); dates=set()
    total=0
    for r in reader:
        total+=1
        symbol=str(r.get(symcol,"")).strip().upper()
        dt=str(r.get(dtcol,"")).strip()
        # input source datetime must remain populated and key unique
        key=(symbol,dt)
        if key in keys: raise ValueError(f"Duplicate all-classified key: {key}")
        keys.add(key); symbols.add(symbol); dates.add(dt[:10])
        cls=r.get("session_class_v06","")
        classes[cls]=classes.get(cls,0)+1
        if r.get("m5_quality_v06")=="INCOMPLETE_M5_IN_V04_POLICY": counts["partial"]+=1
        elif r.get("m5_quality_v06")=="COMPLETE_M5_BY_V04_POLICY_COMPLEMENT": counts["complete"]+=1
        else: raise ValueError("Unknown M5 quality label")
        if (r.get("m5_quality_v06")!="COMPLETE_M5_BY_V04_POLICY_COMPLEMENT"
            or "AUCTION" in cls or cls.startswith("UNCLASSIFIED")):
            expected_review_keys.add(key)
        if r.get("strict_weekday_main_candidate_v06")=="Y":
            counts["main"]+=1
            expected_candidate_keys["main"].add(key)
            if cls!="WEEKDAY_MAIN_CONTINUOUS" or r["m5_quality_v06"]!="COMPLETE_M5_BY_V04_POLICY_COMPLEMENT" or r["eligibility_pair_status_v06"]!="PASS":
                raise ValueError("Strict main candidate violates eligibility/session/quality")
        if r.get("sensitivity_uds_candidate_v06")=="Y":
            counts["uds"]+=1
            expected_candidate_keys["uds"].add(key)
            if cls!="WEEKDAY_UDS_CONTINUOUS" or r["allow_morning_session"]!="Y" or r["m5_quality_v06"]!="COMPLETE_M5_BY_V04_POLICY_COMPLEMENT":
                raise ValueError("UDS candidate violates eligibility/session/quality")
        if r.get("sensitivity_vds_candidate_v06")=="Y":
            counts["vds"]+=1
            expected_candidate_keys["vds"].add(key)
            if cls!="WEEKDAY_VDS_CONTINUOUS" or r["allow_evening_session"]!="Y" or r["m5_quality_v06"]!="COMPLETE_M5_BY_V04_POLICY_COMPLEMENT":
                raise ValueError("VDS candidate violates eligibility/session/quality")
        if r.get("sensitivity_dsvs_candidate_v06")=="Y":
            counts["dsvs"]+=1
            expected_candidate_keys["dsvs"].add(key)
            if cls!="DSVS_CONTINUOUS" or r["allow_weekend_session"]!="Y" or r["m5_quality_v06"]!="COMPLETE_M5_BY_V04_POLICY_COMPLEMENT":
                raise ValueError("DSVS candidate violates eligibility/session/quality")
        if cls.startswith("UNCLASSIFIED"): counts["unclassified"]+=1
        if r.get("eligibility_pair_status_v06")!="PASS":
            raise ValueError("Unverified pair leaked into M5 classified output")
    check("classified_row_count",total==meta.get("input_m5_rows"),f"rows={total}")
    check("unique_m5_keys",len(keys)==total,f"unique={len(keys)}")
    check("symbol_count",len(symbols)==39,str(len(symbols)))
    check("date_count",len(dates)==86,str(len(dates)))
    check("session_class_reconciliation",sum(classes.values())==total,f"classes={sum(classes.values())}")
    check("partial_count",counts["partial"]==84886,str(counts["partial"]))
    check("complete_count",counts["complete"]==510966,str(counts["complete"]))
    check("verified_pair_status_all_pass",True,"all classified source rows have PASS pair status")

    files=[
        ("core39_m5_weekday_main_strict_v06.csv","main","strict_weekday_main_candidate_v06"),
        ("core39_m5_weekday_uds_sensitivity_v06.csv","uds","sensitivity_uds_candidate_v06"),
        ("core39_m5_weekday_vds_sensitivity_v06.csv","vds","sensitivity_vds_candidate_v06"),
        ("core39_m5_dsvs_sensitivity_v06.csv","dsvs","sensitivity_dsvs_candidate_v06"),
    ]
    candidate_keys=set()
    for filename,keyname,flag in files:
        hh,rr=read_csv(output/filename)
        if flag not in hh: raise ValueError(f"{filename}: missing {flag}")
        n=0
        local=set()
        for r in rr:
            n+=1
            sym=str(r.get(symcol,"")).strip().upper()
            dt=str(r.get(dtcol,"")).strip()
            key=(sym,dt)
            if key in local: raise ValueError(f"Duplicate row in {filename}: {key}")
            local.add(key)
            if key not in keys: raise ValueError(f"Candidate row not in classified source: {key}")
            if r.get(flag)!="Y": raise ValueError(f"Candidate flag not Y in {filename}")
            if key in candidate_keys: raise ValueError(f"Candidate sets overlap: {key}")
            candidate_keys.add(key)
        check(f"{keyname}_candidate_reconcile",
              n==counts[keyname] and local==expected_candidate_keys[keyname],
              f"rows={n}; expected_keys={len(expected_candidate_keys[keyname])}")

    # Review table must contain all partial bars and all auction/unclassified bars.
    review_path=output/"core39_m5_auction_partial_unclassified_review_v06.csv"
    _,rr=read_csv(review_path)
    review_n=0; review_keys=set()
    for r in rr:
        review_n+=1
        key=(str(r.get(symcol,"")).strip().upper(),str(r.get(dtcol,"")).strip())
        if key not in keys: raise ValueError(f"Review row not in classified source: {key}")
        if key in review_keys: raise ValueError(f"Duplicate review row: {key}")
        review_keys.add(key)
    check("review_rows_reconcile",
          review_n==meta.get("auction_partial_unclassified_review_rows") and review_keys==expected_review_keys,
          f"rows={review_n}; expected_keys={len(expected_review_keys)}")
    check("candidates_disjoint_from_review",len(candidate_keys.intersection(review_keys))==0,
          f"overlap={len(candidate_keys.intersection(review_keys))}")

    # Pair audit confirms explicit Y/N; ensure no bad flag was interpreted as Y.
    pair_path=Path(meta["input_pair_audit_path"])
    hp,pr=read_csv(pair_path)
    flags_ok=True; pcount=0
    for r in pr:
        pcount+=1
        if r.get("status")!="PASS": flags_ok=False
        for c in ("raw_uds_values","raw_vds_values","raw_dsvs_values"):
            if r.get(c) not in ("Y","N"): flags_ok=False
    check("pair_audit_rows_3354",pcount==3354,str(pcount))
    check("pair_audit_flags_explicit",flags_ok,str(flags_ok))

    # Recalculate hashes directly from current inputs.
    paths={
        Path(meta["input_m5_path"]).name: Path(meta["input_m5_path"]),
        Path(meta["input_pair_audit_path"]).name: Path(meta["input_pair_audit_path"]),
        Path(meta["input_partial_policy_path"]).name: Path(meta["input_partial_policy_path"]),
    }
    current={name:sha256(path) for name,path in paths.items()}
    expected=meta.get("source_hashes_before",{})
    check("source_hashes_current_match",current==expected,"all input hashes match")
    check("no_network_or_orders",meta.get("network_or_quik") is False and meta.get("orders_sent") is False)
    check("no_candles_created",meta.get("candles_created") is False)
    check("no_interpolation",meta.get("interpolation_or_forward_fill") is False)
    failures=[x for x in checks if not x[1]]
    print(f"\nQA checks: {len(checks)}; failures: {len(failures)}")
    print(f"Strict main={counts['main']:,}; UDS={counts['uds']:,}; VDS={counts['vds']:,}; DSVS={counts['dsvs']:,}; Unclassified={counts['unclassified']:,}")
    print(f"STATUS: {'PASS' if not failures else 'FAIL'}")
    return 0 if not failures else 2

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--self-test",action="store_true")
    ap.add_argument("--output",default=None)
    args=ap.parse_args()
    if args.self_test:
        self_test(); return 0
    if not args.output:
        raise ValueError("--output is required")
    return run(Path(args.output))

if __name__=="__main__":
    try: sys.exit(main())
    except Exception as exc:
        print(f"FATAL QA: {exc}",file=sys.stderr); sys.exit(2)
