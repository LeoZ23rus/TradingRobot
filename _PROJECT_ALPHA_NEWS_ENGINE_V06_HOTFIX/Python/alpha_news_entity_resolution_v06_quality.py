#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent structural and lineage QA for News Engine v0.6 outputs."""
from __future__ import annotations
import argparse, csv, hashlib, json, sys
from collections import defaultdict
from pathlib import Path

VERSION = "0.1"
DELIMITER = ";"


def sha256(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
    return h.hexdigest()


def read_csv(path):
    with path.open("r",encoding="utf-8-sig",newline="") as f:
        r=csv.DictReader(f,delimiter=DELIMITER)
        if not r.fieldnames: raise ValueError(f"Missing header: {path}")
        return list(r),set(r.fieldnames)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--project-root",type=Path,default=Path(__file__).resolve().parents[2])
    parser.add_argument("--out-dir",type=Path,default=None)
    args=parser.parse_args()
    root=args.project_root
    data=root/"TradingRobotData"
    out=args.out_dir or data/"alpha_news_engine_v06"
    meta_path=out/"alpha_news_engine_v06_meta.json"
    if not meta_path.is_file():
        print("FAIL: metadata not found:",meta_path); return 2
    meta=json.loads(meta_path.read_text(encoding="utf-8-sig"))
    news_path=Path(meta["news_input"]); master_path=Path(meta["instrument_master_input"])
    resolved_path=out/"alpha_news_events_resolved_v06.csv"
    candidates_path=out/"alpha_news_resolution_candidates_v06.csv"
    errors=[]; warnings=[]
    try:
        news,news_cols=read_csv(news_path)
        master,master_cols=read_csv(master_path)
        resolved,res_cols=read_csv(resolved_path)
        candidates,cand_cols=read_csv(candidates_path)
    except Exception as e:
        print("FAIL: read error:",repr(e)); return 3

    secids={r.get("secid","").strip().upper() for r in master}
    ids=[r.get("event_id","").strip() for r in resolved]
    if len(ids)!=len(set(ids)): errors.append("duplicate event_id in resolved output")
    if len(resolved)!=len(news): errors.append("resolved row count differs from classified input")
    if len(resolved)!=meta.get("news_rows"): errors.append("resolved row count differs from metadata")
    if len(master)!=meta.get("instrument_master_rows"): errors.append("master row count differs from metadata")
    if sha256(news_path)!=meta.get("news_sha256"): errors.append("news input SHA256 changed")
    if sha256(master_path)!=meta.get("instrument_master_sha256"): errors.append("instrument master SHA256 changed")

    candidate_map=defaultdict(set)
    for r in candidates:
        eid=r.get("event_id",""); secid=r.get("secid","").strip().upper()
        if not eid or not secid: errors.append("empty event_id/secid in candidate output")
        if secid not in secids: errors.append(f"candidate SECID absent from master: {secid}")
        candidate_map[eid].add(secid)
        if r.get("strategy_eligibility") != "NOT_APPROVED": errors.append(f"strategy eligibility changed for {secid}")
    for r in resolved:
        eid=r.get("event_id","")
        out_ids={x for x in (r.get("resolved_secids_v06") or "").split("|") if x}
        if out_ids!=candidate_map.get(eid,set()): errors.append(f"candidate lineage mismatch for {eid}")
        if r.get("risk_state_v06")!="UNKNOWN": errors.append(f"risk state not UNKNOWN for {eid}")
        if r.get("sentiment_polarity_v06")!="UNKNOWN": errors.append(f"polarity not UNKNOWN for {eid}")
        if r.get("event_direction_v06")!="UNKNOWN": errors.append(f"direction not UNKNOWN for {eid}")
        if r.get("resolution_candidate_count_v06")!=str(len(out_ids)):
            errors.append(f"candidate count mismatch for {eid}")
    if len(candidates)!=meta.get("resolved_candidate_rows"): errors.append("candidate row count differs from metadata")
    if meta.get("orders_sent") is not False: errors.append("metadata does not affirm orders_sent=false")
    if meta.get("quik_connection") is not False: errors.append("metadata does not affirm quik_connection=false")
    if meta.get("risk_state_assigned") is not False: errors.append("metadata risk_state_assigned must be false")
    if meta.get("sentiment_polarity_assigned") is not False: errors.append("metadata sentiment_polarity_assigned must be false")

    status_counts={}
    for r in resolved: status_counts[r.get("resolution_status_v06","")]=status_counts.get(r.get("resolution_status_v06",""),0)+1
    print("="*72); print("PROJECT ALPHA — NEWS ENGINE v0.6 INDEPENDENT QA")
    print("Resolved events:",len(resolved),"| candidate rows:",len(candidates))
    print("Resolution status:",json.dumps(meta.get("resolution_status_counts",{}),ensure_ascii=False,sort_keys=True))
    print("Input hashes unchanged:",sha256(news_path)==meta.get("news_sha256") and sha256(master_path)==meta.get("instrument_master_sha256"))
    print("Orders sent:",meta.get("orders_sent"),"| QUIK:",meta.get("quik_connection"))
    if errors:
        print("STATUS: FAIL",len(errors))
        for e in errors[:100]: print("ERROR:",e)
        return 1
    print("STATUS: PASS")
    return 0

if __name__=="__main__":
    try: raise SystemExit(main())
    except Exception as exc:
        print("FATAL:",type(exc).__name__,str(exc)); raise SystemExit(10)
