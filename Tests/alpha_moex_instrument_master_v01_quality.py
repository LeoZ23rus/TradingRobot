#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent QA for PROJECT ALPHA MOEX Instrument Master v0.1.
Read-only. Validates row completeness, joins, lot sizes, SecType mappings,
metadata and the invariant that every strategy_eligibility remains NOT_APPROVED.
"""
from __future__ import annotations
import csv, json, sys
from collections import Counter
from pathlib import Path

ROOT=Path(__file__).resolve().parent.parent
DATA=ROOT/"TradingRobotData"
CSV_IN=DATA/"alpha_moex_instrument_master_v01.csv"
META_IN=DATA/"alpha_moex_instrument_master_v01_meta.json"
REQUIRED={"secid","primary_boardid_source","listing_boardid","sec_type_code","instrument_class_resolved",
          "lot_size_official","join_status","type_crosscheck_status","lot_size_check_status",
          "strategy_eligibility","raw_universe_json","raw_listing_json"}
VALID_CODES=set("123456789ABCDEFGHIJ")
VALID_JOIN={"MATCHED_PRIMARY_BOARD","DUPLICATE_PRIMARY_BOARD_ROWS_REVIEW",
            "SECID_FOUND_ON_OTHER_BOARDS_ONLY","SECID_NOT_FOUND_IN_OFFICIAL_LISTING"}


def validate(rows, fields, meta):
    errors=[]; warnings=[]; counts=Counter(); secids=[]
    if not REQUIRED.issubset(set(fields or [])):
        errors.append("Missing required columns: "+", ".join(sorted(REQUIRED-set(fields or []))))
    for i,row in enumerate(rows,1):
        secid=(row.get("secid") or "").strip().upper(); secids.append(secid)
        if not secid: errors.append(f"Row {i}: empty SECID")
        if row.get("strategy_eligibility")!="NOT_APPROVED": errors.append(f"Row {i} ({secid}): strategy_eligibility must remain NOT_APPROVED")
        join=row.get("join_status") or ""; counts["JOIN:"+join]+=1
        if join not in VALID_JOIN: errors.append(f"Row {i} ({secid}): invalid join_status {join!r}")
        if join=="MATCHED_PRIMARY_BOARD":
            if not row.get("listing_boardid"): errors.append(f"Row {i} ({secid}): matched row has no listing_boardid")
            if row.get("listing_boardid")!=(row.get("primary_boardid_source") or ""):
                errors.append(f"Row {i} ({secid}): listing board differs from primary board")
            if not row.get("raw_listing_json"):
                errors.append(f"Row {i} ({secid}): matched row missing raw listing evidence")
            code=(row.get("sec_type_code") or "").strip().upper()
            if code not in VALID_CODES: warnings.append(f"{secid}: unknown/empty official SecType {code!r}")
            lot=(row.get("lot_size_official") or "").strip()
            try: lot_num=float(lot.replace(",",".")) if lot else 0
            except ValueError: lot_num=0
            if lot_num<=0: warnings.append(f"{secid}: official lot size is blank or invalid")
            if row.get("isin") and row.get("listing_isin") and row.get("isin").upper()!=row.get("listing_isin").upper():
                warnings.append(f"{secid}: source ISIN differs from official listing ISIN")
        else:
            if row.get("listing_boardid") or row.get("raw_listing_json"):
                errors.append(f"Row {i} ({secid}): non-matched row contains selected listing details")
            warnings.append(f"{secid}: no exact primary-board match ({join})")
        cross=row.get("type_crosscheck_status") or ""
        counts["TYPE:"+cross]+=1
        if cross=="CLASSIFICATION_MISMATCH_REVIEW": warnings.append(f"{secid}: initial type differs from official SecType")
        lotstatus=row.get("lot_size_check_status") or ""
        counts["LOT:"+lotstatus]+=1
        if row.get("raw_universe_json"):
            try:
                raw=json.loads(row["raw_universe_json"])
                if not isinstance(raw,dict): errors.append(f"Row {i} ({secid}): raw_universe_json is not an object")
            except Exception as exc: errors.append(f"Row {i} ({secid}): invalid raw_universe_json ({type(exc).__name__})")
        else: errors.append(f"Row {i} ({secid}): raw_universe_json is empty")
    duplicates=[x for x,n in Counter(secids).items() if x and n>1]
    if duplicates: errors.append(f"Duplicate SECID rows: {len(duplicates)}")
    if not isinstance(meta,dict): errors.append("Metadata root must be an object")
    else:
        if meta.get("schema_version")!="0.1": errors.append("Unexpected metadata schema_version")
        if meta.get("http_status")!=200: errors.append("Metadata HTTP status is not 200")
        if meta.get("tls_context") in (None,""): errors.append("Metadata TLS context is missing")
        if meta.get("input_universe_rows")!=len(rows): errors.append("Output row count does not match input universe row count")
        if meta.get("output_rows")!=len(rows): errors.append("Metadata output_rows does not match CSV rows")
        if not meta.get("archive_sha256"): errors.append("Archive SHA256 missing")
        if meta.get("strategy_eligibility")!="NOT_APPROVED for every instrument": errors.append("Metadata strategy eligibility invariant missing")
        if not meta.get("completed", True): errors.append("Metadata says collection did not complete")
    return {"errors":errors,"warnings":warnings,"counts":counts,"duplicates":duplicates}


def self_test():
    fields=sorted(REQUIRED)
    good={k:"" for k in fields}
    good.update({"secid":"AAA","primary_boardid_source":"TQBR","listing_boardid":"TQBR","sec_type_code":"1",
      "instrument_class_resolved":"COMMON_SHARE","lot_size_official":"10","join_status":"MATCHED_PRIMARY_BOARD",
      "type_crosscheck_status":"CONSISTENT","lot_size_check_status":"VALID_POSITIVE_LOT_SIZE",
      "strategy_eligibility":"NOT_APPROVED","raw_universe_json":"{}","raw_listing_json":"{}"})
    meta={"schema_version":"0.1","http_status":200,"tls_context":"certifi","input_universe_rows":1,
      "output_rows":1,"archive_sha256":"abc","strategy_eligibility":"NOT_APPROVED for every instrument","completed":True}
    tests=[]
    r=validate([good],fields,meta); tests.append(("VALID_MATCHED_SAMPLE_PASSES",not r["errors"]))
    r=validate([good,good],fields,{**meta,"input_universe_rows":2,"output_rows":2}); tests.append(("DUPLICATE_SECID_REJECTED",bool(r["errors"])))
    r=validate([{**good,"listing_boardid":"TQBR1"}],fields,meta); tests.append(("WRONG_PRIMARY_BOARD_REJECTED",bool(r["errors"])))
    r=validate([{**good,"strategy_eligibility":"APPROVED"}],fields,meta); tests.append(("APPROVED_FLAG_REJECTED",bool(r["errors"])))
    r=validate([{**good,"sec_type_code":"?"}],fields,meta); tests.append(("UNKNOWN_SECTYPE_WARNED",bool(r["warnings"])))
    r=validate([{**good,"lot_size_official":""}],fields,meta); tests.append(("MISSING_LOT_WARNED",bool(r["warnings"])))
    r=validate([{**good,"join_status":"SECID_NOT_FOUND_IN_OFFICIAL_LISTING","listing_boardid":"","raw_listing_json":""}],fields,meta)
    tests.append(("NO_PRIMARY_BOARD_MATCH_REVIEWED",bool(r["warnings"]) and not r["errors"]))
    r=validate([good],fields,{**meta,"output_rows":2}); tests.append(("METADATA_ROW_COUNT_MISMATCH_REJECTED",bool(r["errors"])))
    r=validate([{**good,"raw_listing_json":""}],fields,meta); tests.append(("MISSING_RAW_LISTING_EVIDENCE_REJECTED",bool(r["errors"])))
    errors=sum(not passed for _,passed in tests)
    print("="*72); print("PROJECT ALPHA — INSTRUMENT MASTER QUALITY SELF-TEST"); print("="*72)
    for name,ok in tests: print(f"{name}: {'PASS' if ok else 'FAIL'}")
    print(f"Total tests: {len(tests)}"); print(f"Total test errors: {errors}")
    print("STATUS:","SELF-TEST PASSED" if not errors else "SELF-TEST FAILED")
    return 0 if not errors else 1


def main():
    if "--self-test" in sys.argv[1:]: return self_test()
    print("="*72); print("PROJECT ALPHA — MOEX INSTRUMENT MASTER QUALITY AUDIT"); print("Version: 0.1"); print("="*72)
    try:
        if not CSV_IN.exists() or not META_IN.exists(): raise FileNotFoundError("Instrument Master CSV/meta not found; run enrichment first")
        with CSV_IN.open("r",encoding="utf-8-sig",newline="") as f:
            reader=csv.DictReader(f,delimiter=";"); fields=reader.fieldnames or []; rows=list(reader)
        with META_IN.open("r",encoding="utf-8-sig") as f: meta=json.load(f)
        report=validate(rows,fields,meta)
        print("Rows:",len(rows)); print("DBF source records:",meta.get("dbf_source_records")); print("Output rows:",meta.get("output_rows"))
        for title,prefix in (("JOIN STATUS","JOIN:"),("OFFICIAL TYPE CROSSCHECK","TYPE:"),("LOT SIZE STATUS","LOT:")):
            print("\n---",title,"---")
            for k,v in sorted(report["counts"].items()):
                if k.startswith(prefix): print(k[len(prefix):]+":",v)
        print("\n--- VALIDATION RESULT ---"); print("Errors:",len(report["errors"])); print("Warnings:",len(report["warnings"]))
        for x in report["errors"][:25]: print("ERROR:",x)
        for x in report["warnings"][:40]: print("WARNING:",x)
        print("\nStrategy eligibility remains NOT_APPROVED for every instrument.")
        print("Source Universe and News files were not modified. No QUIK. No orders.")
        if report["errors"]: print("STATUS: VALIDATION FAILED"); return 1
        if report["warnings"]: print("STATUS: VALIDATION PASSED WITH WARNINGS"); return 0
        print("STATUS: VALIDATION PASSED"); return 0
    except Exception as exc:
        print(f"AUDIT ERROR: {type(exc).__name__}: {exc}",file=sys.stderr); print("STATUS: VALIDATION FAILED",file=sys.stderr); return 1

if __name__=="__main__": raise SystemExit(main())
