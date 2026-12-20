#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PROJECT ALPHA — MOEX Instrument Master Enrichment v0.1.

Enriches alpha_moex_market_universe_v02.csv from MOEX's official daily
security/board listing file. All joins are by SECID + primary BOARDID.
READ ONLY; no QUIK; no orders; no source files overwritten; no strategy approval.
Python 3.10+, standard library plus the project's verified TLS helper.
"""
from __future__ import annotations
import argparse, csv, hashlib, json, re, sys, urllib.error, urllib.request, zipfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Any

try:
    import alpha_moex_market_universe_v02 as base
except ImportError:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import alpha_moex_market_universe_v02 as base

VERSION = "0.1"
SOURCE_URL = "https://iss.moex.com/file/stock_boardsecid/SL.ZIP"
SOURCE_PAGE = "https://www.moex.com/ru/SecuritiesListing.aspx"
ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "TradingRobotData"
INPUT = DATA / "alpha_moex_market_universe_v02.csv"
OUTPUT = DATA / "alpha_moex_instrument_master_v01.csv"
META_OUT = DATA / "alpha_moex_instrument_master_v01_meta.json"
MAX_ZIP = 50 * 1024 * 1024

# SecType mapping copied from the official MOEX Securities Listing page.
TYPE_MAP = {
 "1": ("COMMON_SHARE", "EQUITY_CANDIDATE", "Акция обыкновенная"),
 "2": ("PREFERRED_SHARE", "EQUITY_CANDIDATE", "Акция привилегированная"),
 "3": ("GOVERNMENT_BOND", "NON_EQUITY_REVIEW", "Государственные облигации"),
 "4": ("REGIONAL_BOND", "NON_EQUITY_REVIEW", "Региональные облигации"),
 "5": ("CENTRAL_BANK_BOND", "NON_EQUITY_REVIEW", "Облигации центральных банков"),
 "6": ("CORPORATE_BOND", "NON_EQUITY_REVIEW", "Корпоративные облигации"),
 "7": ("MFO_BOND", "NON_EQUITY_REVIEW", "Облигации МФО"),
 "8": ("EXCHANGE_BOND", "NON_EQUITY_REVIEW", "Биржевые облигации"),
 "9": ("OPEN_END_FUND_UNIT", "FUND_REVIEW", "Паи открытых ПИФов"),
 "A": ("INTERVAL_FUND_UNIT", "FUND_REVIEW", "Паи интервальных ПИФов"),
 "B": ("CLOSED_END_FUND_UNIT", "FUND_REVIEW", "Паи закрытых ПИФов"),
 "C": ("MUNICIPAL_BOND", "NON_EQUITY_REVIEW", "Муниципальные облигации"),
 "D": ("DEPOSITARY_RECEIPT", "REVIEW_SEPARATELY", "Депозитарные расписки"),
 "E": ("FOREIGN_FUND_ETF", "FUND_REVIEW", "Бумаги иностранных инвестиционных фондов (ETF)"),
 "F": ("MORTGAGE_CERTIFICATE", "NON_EQUITY_REVIEW", "Ипотечный сертификат"),
 "G": ("SECURITIES_BASKET", "NON_EQUITY_REVIEW", "Корзина бумаг"),
 "H": ("ADDITIONAL_LIST_IDENTIFIER", "EXCLUDE_REVIEW", "Дополнительный идентификатор списка"),
 "I": ("ETC_COMMODITY", "FUND_REVIEW", "ETC (товарные инструменты)"),
 "J": ("EXCHANGE_TRADED_FUND_UNIT", "FUND_REVIEW", "Пай биржевого ПИФа"),
}

FIELDS = [
 "secid","shortname","security_name","isin","regnumber","issuer_id","issuer_title",
 "primary_boardid_source","security_type_source","security_group_source","initial_instrument_class",
 "initial_universe_bucket","listing_trade_date","listing_session_date","listing_boardid",
 "sec_type_code","sec_type_description","instrument_class_resolved","universe_bucket_resolved",
 "listing_isin","lot_size_official","min_step_official","face_value_official","face_unit_official",
 "listing_level","issuer_country_code","variable_face_value_flag","high_risk_flag",
 "qualified_investor_flag","morning_session_flag","evening_session_flag","weekend_session_flag",
 "full_covered_limit","available_listing_boards","join_status","type_crosscheck_status",
 "lot_size_check_status","strategy_eligibility","source_url","fetched_at_utc",
 "raw_universe_json","raw_listing_json"
]


def now_utc():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def norm_key(v):
    return re.sub(r"[^A-Z0-9]", "", str(v or "").upper())


def clean(v, n=500):
    return re.sub(r"[\r\n\t]+", " ", str(v or "")).strip()[:n]


def getv(row: dict, *names):
    d = {norm_key(k): v for k, v in row.items()}
    for name in names:
        v = d.get(norm_key(name))
        if v is not None and str(v).strip():
            return clean(v)
    return ""


def decode_dbf_text(raw: bytes) -> str:
    raw = raw.rstrip(b" \x00")
    if not raw: return ""
    for enc in ("cp1251", "utf-8", "cp866"):
        try: return raw.decode(enc).strip()
        except UnicodeDecodeError: pass
    return raw.decode("cp1251", errors="replace").strip()


def parse_dbf(raw: bytes):
    """Small defensive DBF reader (dBase field descriptors and fixed records)."""
    if len(raw) < 33: raise ValueError("DBF header is incomplete")
    count = int.from_bytes(raw[4:8], "little")
    hlen = int.from_bytes(raw[8:10], "little")
    rlen = int.from_bytes(raw[10:12], "little")
    if hlen < 33 or hlen > len(raw) or rlen < 2: raise ValueError("Invalid DBF header lengths")
    fields, pos = [], 32
    while pos < hlen and raw[pos] != 0x0D:
        desc = raw[pos:pos+32]
        if len(desc) != 32: raise ValueError("Truncated DBF field descriptor")
        name = desc[:11].split(b"\x00",1)[0].decode("ascii", errors="replace").strip().upper()
        flen = desc[16]
        if not name or flen <= 0: raise ValueError("Invalid DBF field descriptor")
        fields.append((name, flen, chr(desc[11])))
        pos += 32
    if not fields: raise ValueError("DBF contains no fields")
    if 1 + sum(x[1] for x in fields) > rlen: raise ValueError("DBF fields exceed record size")
    if hlen + count*rlen > len(raw): raise ValueError("DBF data area is truncated")
    rows=[]
    for i in range(count):
        rec=raw[hlen+i*rlen:hlen+(i+1)*rlen]
        if rec[:1] == b"*": continue
        off=1; row={}
        for name, flen, _ in fields:
            row[name]=decode_dbf_text(rec[off:off+flen]); off += flen
        rows.append(row)
    return rows, [{"name":n,"length":l,"type":t} for n,l,t in fields]


def extract_dbf(zip_bytes: bytes):
    if not zip_bytes: raise ValueError("MOEX returned an empty response")
    if len(zip_bytes)>MAX_ZIP: raise ValueError("MOEX ZIP exceeds 50 MB safety limit")
    if not zip_bytes.startswith(b"PK"):
        preview=clean(zip_bytes[:200].decode("utf-8",errors="replace"),200)
        raise ValueError(f"Response is not a ZIP archive; preview={preview!r}")
    try:
        with zipfile.ZipFile(BytesIO(zip_bytes)) as z:
            bad=z.testzip()
            if bad: raise ValueError(f"ZIP CRC check failed for {bad}")
            candidates=[x for x in z.infolist() if not x.is_dir() and x.filename.lower().endswith(".dbf")]
            if not candidates: raise ValueError("Official ZIP contains no DBF member")
            dbf=max(candidates,key=lambda x:x.file_size)
            if dbf.file_size>100*1024*1024: raise ValueError("DBF member exceeds 100 MB safety limit")
            return dbf.filename,z.read(dbf)
    except zipfile.BadZipFile as e:
        raise ValueError("MOEX response is not a valid ZIP archive") from e


def fetch_official_file():
    contexts=base.build_ssl_context_candidates()
    if not contexts: raise RuntimeError("No verified TLS context available; insecure TLS is not permitted")
    req=urllib.request.Request(SOURCE_URL,headers={"User-Agent":"PROJECT-ALPHA-INSTRUMENT-MASTER/0.1","Accept":"application/zip, application/octet-stream, */*;q=0.5"})
    cert_errors=[]; last=""
    for name,ctx in contexts:
        try:
            with urllib.request.urlopen(req,timeout=45,context=ctx) as r:
                status=int(getattr(r,"status",200)); body=r.read(MAX_ZIP+1)
                if status!=200: raise RuntimeError(f"HTTP {status}")
                if len(body)>MAX_ZIP: raise RuntimeError("ZIP exceeds 50 MB safety limit")
                return body,status,name,r.headers.get("Content-Type","") if r.headers else ""
        except urllib.error.HTTPError as e:
            if e.code in (401,403):
                raise RuntimeError(f"MOEX returned HTTP {e.code}; official securities-listing file may require authentication. No bypass attempted.") from e
            last=f"HTTP_{e.code}: {clean(e.reason,180)}"
        except urllib.error.URLError as e:
            if base.is_certificate_verification_error(e): cert_errors.append(f"{name}: {clean(e,180)}"); continue
            last=f"URLError ({name}): {clean(e,220)}"
        except (OSError,TimeoutError,RuntimeError) as e:
            last=f"{type(e).__name__} ({name}): {clean(e,220)}"
    if cert_errors: raise RuntimeError("TLS_CERTIFICATE_VERIFICATION_FAILED: "+" || ".join(cert_errors))
    raise RuntimeError(last or "Unknown MOEX download error")


def map_type(code):
    return TYPE_MAP.get(clean(code,8).upper(),("UNKNOWN_REQUIRES_REVIEW","UNCLASSIFIED_REVIEW","Неизвестный код типа"))


def normalize_listing(rows):
    out=[]
    for raw in rows:
        secid=getv(raw,"SECURITYID","SECID","SECURITY_ID").upper()
        board=getv(raw,"BOARDID","BOARD_ID").upper()
        if not secid or not board: continue
        code=getv(raw,"SECTYPE","SEC_TYPE","TYPE").upper()
        cls,bucket,label=map_type(code)
        out.append({
          "secid":secid,"boardid":board,"trade_date":getv(raw,"TRADEDATE","TRADE_DATE"),
          "session_date":getv(raw,"TRDSESDATE","TRDSES_DATE","TRADE_SESSION_DATE"),
          "sec_type_code":code,"sec_type_description":label,"instrument_class":cls,"universe_bucket":bucket,
          "isin":getv(raw,"ISIN").upper(),"lot_size":getv(raw,"LOTSIZE","LOT_SIZE"),
          "min_step":getv(raw,"MINSTEP","MIN_STEP"),"face_value":getv(raw,"FACEVALUE","FACE_VALUE"),
          "face_unit":getv(raw,"FACEUNIT","FACE_UNIT").upper(),"listing_level":getv(raw,"LISTLEVEL","LIST_LEVEL"),
          "country_code":getv(raw,"COUNTRYCOD","COUNTRY_CODE").upper(),
          "variable_face_value_flag":getv(raw,"VARFACEVAL","VAR_FACE_VAL").upper(),
          "high_risk_flag":getv(raw,"HIGHRISK","HIGH_RISK").upper(),
          "qualified_investor_flag":getv(raw,"QINVESTOR","Q_INVESTOR").upper(),
          "morning_session_flag":getv(raw,"MORNINGSES","MORNING_SES").upper(),
          "evening_session_flag":getv(raw,"EVENINGSES","EVENING_SES").upper(),
          "weekend_session_flag":getv(raw,"WEEKENDSES","WEEKEND_SES").upper(),
          "full_covered_limit":getv(raw,"FULLCOVEREDLIMIT","FULL_COVERED_LIMIT"),
          "raw_listing_json":json.dumps(raw,ensure_ascii=False,sort_keys=True,separators=(",",":"))
        })
    return out


def load_universe():
    if not INPUT.exists(): raise FileNotFoundError(f"Missing input Universe: {INPUT}")
    with INPUT.open("r",encoding="utf-8-sig",newline="") as f:
        reader=csv.DictReader(f,delimiter=";")
        required={"secid","primary_boardid","strategy_eligibility","raw_fields_json"}
        missing=required-set(reader.fieldnames or [])
        if missing: raise ValueError("Universe CSV missing columns: "+", ".join(sorted(missing)))
        rows=list(reader)
    secids=[clean(x.get("secid")).upper() for x in rows]
    if not rows or any(not x for x in secids): raise ValueError("Universe CSV is empty or contains empty SECID")
    if len(secids)!=len(set(secids)): raise ValueError("Duplicate SECID in input Universe")
    if any(x.get("strategy_eligibility")!="NOT_APPROVED" for x in rows): raise ValueError("Input Universe contains an instrument not marked NOT_APPROVED")
    return rows


def build_master(universe, listing):
    by_pair=defaultdict(list); boards=defaultdict(set)
    for x in listing:
        by_pair[(x["secid"],x["boardid"])].append(x); boards[x["secid"]].add(x["boardid"])
    output=[]; joins=Counter(); types=Counter(); lots=Counter(); conflicts=0
    for src in universe:
        secid=clean(src.get("secid")).upper(); primary=clean(src.get("primary_boardid")).upper()
        candidates=by_pair.get((secid,primary),[]) if primary else []
        chosen=max(candidates,key=lambda x:(x["trade_date"],x["session_date"])) if candidates else None
        if chosen: join="MATCHED_PRIMARY_BOARD" if len(candidates)==1 else "DUPLICATE_PRIMARY_BOARD_ROWS_REVIEW"
        elif boards.get(secid): join="SECID_FOUND_ON_OTHER_BOARDS_ONLY"
        else: join="SECID_NOT_FOUND_IN_OFFICIAL_LISTING"
        joins[join]+=1
        initial=src.get("instrument_class","")
        official=chosen["instrument_class"] if chosen else ""
        code=chosen["sec_type_code"] if chosen else ""
        if not chosen: cross="NOT_CHECKED_NO_PRIMARY_BOARD_MATCH"
        elif official=="UNKNOWN_REQUIRES_REVIEW": cross="UNKNOWN_OFFICIAL_SECTYPE_REVIEW"
        elif initial in ("","UNKNOWN_REQUIRES_REVIEW"): cross="RESOLVED_BY_OFFICIAL_SECTYPE"
        elif initial==official: cross="CONSISTENT"
        else: cross="CLASSIFICATION_MISMATCH_REVIEW"; conflicts+=1
        lotsize=chosen["lot_size"] if chosen else ""
        try: lotnum=float(lotsize.replace(",",".")) if lotsize else 0
        except ValueError: lotnum=0
        lotstatus="VALID_POSITIVE_LOT_SIZE" if lotnum>0 else ("INVALID_LOT_SIZE" if lotsize else "LOT_SIZE_NOT_AVAILABLE")
        lots[lotstatus]+=1; types[official or "NOT_MATCHED"]+=1
        row={
          "secid":secid,"shortname":src.get("shortname",""),"security_name":src.get("security_name",""),
          "isin":src.get("isin",""),"regnumber":src.get("regnumber",""),"issuer_id":src.get("issuer_id",""),
          "issuer_title":src.get("issuer_title",""),"primary_boardid_source":primary,
          "security_type_source":src.get("security_type",""),"security_group_source":src.get("security_group",""),
          "initial_instrument_class":initial,"initial_universe_bucket":src.get("universe_bucket",""),
          "listing_trade_date":chosen["trade_date"] if chosen else "",
          "listing_session_date":chosen["session_date"] if chosen else "",
          "listing_boardid":chosen["boardid"] if chosen else "","sec_type_code":code,
          "sec_type_description":chosen["sec_type_description"] if chosen else "",
          "instrument_class_resolved":official,"universe_bucket_resolved":chosen["universe_bucket"] if chosen else "",
          "listing_isin":chosen["isin"] if chosen else "","lot_size_official":lotsize,
          "min_step_official":chosen["min_step"] if chosen else "","face_value_official":chosen["face_value"] if chosen else "",
          "face_unit_official":chosen["face_unit"] if chosen else "","listing_level":chosen["listing_level"] if chosen else "",
          "issuer_country_code":chosen["country_code"] if chosen else "",
          "variable_face_value_flag":chosen["variable_face_value_flag"] if chosen else "",
          "high_risk_flag":chosen["high_risk_flag"] if chosen else "",
          "qualified_investor_flag":chosen["qualified_investor_flag"] if chosen else "",
          "morning_session_flag":chosen["morning_session_flag"] if chosen else "",
          "evening_session_flag":chosen["evening_session_flag"] if chosen else "",
          "weekend_session_flag":chosen["weekend_session_flag"] if chosen else "",
          "full_covered_limit":chosen["full_covered_limit"] if chosen else "",
          "available_listing_boards":"|".join(sorted(boards.get(secid,set()))),"join_status":join,
          "type_crosscheck_status":cross,"lot_size_check_status":lotstatus,"strategy_eligibility":"NOT_APPROVED",
          "source_url":SOURCE_URL,"fetched_at_utc":now_utc(),
          "raw_universe_json":src.get("raw_fields_json",""),"raw_listing_json":chosen["raw_listing_json"] if chosen else ""
        }
        output.append(row)
    summary={"join_status_counts":dict(sorted(joins.items())),"official_type_counts":dict(sorted(types.items())),
      "lot_size_status_counts":dict(sorted(lots.items())),"type_conflicts":conflicts,
      "listing_source_rows":len(listing),"unique_listing_secids":len(boards),"unique_listing_pairs":len(by_pair)}
    return output,summary


def diagnose_local():
    rows=load_universe(); t_all=Counter(); g_all=Counter(); t_unk=Counter(); g_unk=Counter(); boards=Counter(); keys=Counter()
    for row in rows:
        boards[clean(row.get("primary_boardid")).upper() or "<EMPTY>"]+=1
        raw=json.loads(row.get("raw_fields_json") or "{}")
        raw={norm_key(k):v for k,v in raw.items()} if isinstance(raw,dict) else {}
        for k in raw:
            if "LOT" in k: keys[k]+=1
        typ=clean(raw.get("TYPE") or raw.get("TYPENAME") or raw.get("SECTYPE") or "<EMPTY>")
        grp=clean(raw.get("GROUP") or raw.get("GROUPNAME") or raw.get("SECURITY_GROUP") or "<EMPTY>")
        t_all[typ]+=1; g_all[grp]+=1
        if row.get("instrument_class")=="UNKNOWN_REQUIRES_REVIEW": t_unk[typ]+=1; g_unk[grp]+=1
    print("="*72); print("PROJECT ALPHA — UNIVERSE SOURCE-FIELD DIAGNOSTICS"); print("="*72)
    print("Universe rows:",len(rows)); print("Unknown instrument class:",sum(t_unk.values()))
    for title,counter in (("PRIMARY BOARD COUNTS",boards),("RAW TYPE COUNTS — ALL",t_all),
                          ("RAW GROUP COUNTS — ALL",g_all),("RAW TYPE COUNTS — UNKNOWN ONLY",t_unk),
                          ("RAW GROUP COUNTS — UNKNOWN ONLY",g_unk),("RAW KEYS CONTAINING LOT",keys)):
        print("\n---",title,"---")
        for k,v in counter.most_common(60): print(f"{k}: {v}")
    print("\nNo network call. No files written. Source files unchanged.")
    return 0


def write_outputs(rows,meta):
    existing=[str(p) for p in (OUTPUT,META_OUT) if p.exists()]
    if existing: raise FileExistsError("Existing outputs preserved: "+", ".join(existing))
    DATA.mkdir(parents=True,exist_ok=True)
    with OUTPUT.open("x",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=FIELDS,delimiter=";",extrasaction="ignore"); w.writeheader(); w.writerows(rows)
    try:
        with META_OUT.open("x",encoding="utf-8-sig",newline="") as f: json.dump(meta,f,ensure_ascii=False,indent=2); f.write("\n")
    except Exception:
        OUTPUT.unlink(missing_ok=True); raise


def self_test():
    # Synthetic dBase file, two board-specific examples.
    specs=[("SECURITYID",10),("BOARDID",4),("LOTSIZE",6),("SECTYPE",1),("ISIN",12)]
    rows=[{"SECURITYID":"AAA","BOARDID":"TQBR","LOTSIZE":"10","SECTYPE":"1","ISIN":"RU0000000001"},
          {"SECURITYID":"BBB","BOARDID":"TQBR","LOTSIZE":"1","SECTYPE":"2","ISIN":"RU0000000002"}]
    hlen=32+32*len(specs)+1; rlen=1+sum(x[1] for x in specs); head=bytearray(32)
    head[0]=3; head[1:4]=bytes([126,11,20]); head[4:8]=len(rows).to_bytes(4,"little"); head[8:10]=hlen.to_bytes(2,"little"); head[10:12]=rlen.to_bytes(2,"little")
    desc=bytearray()
    for name,n in specs:
        d=bytearray(32); d[:len(name)]=name.encode("ascii"); d[11]=ord("C"); d[16]=n; desc.extend(d)
    payload=bytes(head)+bytes(desc)+b"\x0D"
    for row in rows:
        rec=bytearray(b" ")
        for name,n in specs: rec.extend(row[name].encode("ascii").ljust(n,b" "))
        payload+=bytes(rec)
    parsed,meta=parse_dbf(payload); normalized=normalize_listing(parsed)
    common=map_type("1"); pref=map_type("2"); unknown=map_type("?")
    tests=[
      ("DBF_HEADER_AND_ROWS_PARSED",len(parsed)==2 and meta[0]["name"]=="SECURITYID"),
      ("DBF_LOT_SIZE_PARSED",parsed[0]["LOTSIZE"]=="10"),
      ("DBF_BOARD_AND_SECID_PARSED",normalized[0]["secid"]=="AAA" and normalized[0]["boardid"]=="TQBR"),
      ("COMMON_SHARE_CODE_1",common[0]=="COMMON_SHARE"),
      ("PREFERRED_SHARE_CODE_2",pref[0]=="PREFERRED_SHARE"),
      ("DEPOSITARY_RECEIPT_CODE_D",map_type("D")[0]=="DEPOSITARY_RECEIPT"),
      ("ETF_CODE_E",map_type("E")[0]=="FOREIGN_FUND_ETF"),
      ("UNKNOWN_CODE_NOT_GUESSED",unknown[0]=="UNKNOWN_REQUIRES_REVIEW"),
      ("TYPE_LOOKUP_COMPLETE",set(TYPE_MAP)==set("123456789ABCDE FGHIJ".replace(" ",""))),
      ("NO_STRATEGY_APPROVAL_IN_TYPE_MAP",all(x[1]!="APPROVED" for x in TYPE_MAP.values())),
    ]
    errors=sum(not x[1] for x in tests)
    print("="*72); print("PROJECT ALPHA — MOEX INSTRUMENT MASTER SELF-TEST"); print("="*72)
    for name,ok in tests: print(f"{name}: {'PASS' if ok else 'FAIL'}")
    print(f"Total tests: {len(tests)}"); print(f"Total test errors: {errors}")
    print("STATUS:","SELF-TEST PASSED" if not errors else "SELF-TEST FAILED")
    return 0 if not errors else 1


def probe():
    print("="*72); print("PROJECT ALPHA — MOEX INSTRUMENT MASTER PROBE"); print("="*72)
    print("Official source:",SOURCE_URL); print("TLS certificate verification REQUIRED")
    body,status,tls,ctype=fetch_official_file(); member,dbf=extract_dbf(body); rows,fields=parse_dbf(dbf); normalized=normalize_listing(rows)
    print("HTTP status:",status); print("Content-Type:",ctype or "<missing>"); print("TLS context:",tls)
    print("ZIP bytes:",len(body)); print("DBF member:",member); print("DBF records:",len(rows)); print("Parsed listing rows:",len(normalized))
    print("DBF fields:",", ".join(x["name"] for x in fields))
    sber=[x for x in normalized if x["secid"]=="SBER"]
    print("SBER rows found:",len(sber))
    for x in sber[:5]: print(f"  {x['secid']} {x['boardid']} type={x['sec_type_code']} lot={x['lot_size']} ISIN={x['isin']}")
    if not normalized: raise RuntimeError("No parseable SECID+BOARDID rows in official listing")
    print("STATUS: OFFICIAL LISTING PROBE PASSED — no files written")
    return 0


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test",action="store_true")
    parser.add_argument("--probe",action="store_true")
    parser.add_argument("--diagnose-only",action="store_true")
    args=parser.parse_args()
    if args.self_test: return self_test()
    if args.diagnose_only: return diagnose_local()
    if args.probe: return probe()
    print("="*72); print("PROJECT ALPHA — MOEX INSTRUMENT MASTER ENRICHMENT"); print("Version:",VERSION)
    print("Mode: READ ONLY — no QUIK — no orders — no strategy approval")
    try:
        universe=load_universe(); body,status,tls,ctype=fetch_official_file(); member,dbf=extract_dbf(body)
        raw,dbf_fields=parse_dbf(dbf); listing=normalize_listing(raw)
        if not listing: raise RuntimeError("Official listing has no parseable SECID+BOARDID rows")
        master,summary=build_master(universe,listing)
        fetched=now_utc(); meta={"schema_version":VERSION,"created_at_utc":fetched,"source_url":SOURCE_URL,
          "source_page":SOURCE_PAGE,"http_status":status,"content_type":ctype,"tls_context":tls,
          "archive_sha256":hashlib.sha256(body).hexdigest(),"zip_bytes":len(body),"dbf_member":member,
          "dbf_source_records":len(raw),"listing_rows_parsed":len(listing),"dbf_fields":dbf_fields,
          "input_universe":str(INPUT),"input_universe_rows":len(universe),"output_rows":len(master),
          "summary":summary,"strategy_eligibility":"NOT_APPROVED for every instrument",
          "limitations":["MOEX listing is board-specific; only exact primary BOARDID joins populate official fields.",
             "Listing describes the table's published trade/session dates; verify data date before daily trading use.",
             "Liquidity, spread, trading turnover, broker availability and strategy fit are not evaluated."]}
        write_outputs(master,meta)
        print("Input Universe rows:",len(universe)); print("Official listing rows:",len(listing))
        print("DBF source records:",len(raw)); print("Join status:")
        for k,v in summary["join_status_counts"].items(): print(f"  {k}: {v}")
        print("Official type counts:")
        for k,v in summary["official_type_counts"].items(): print(f"  {k}: {v}")
        print("Lot-size status:")
        for k,v in summary["lot_size_status_counts"].items(): print(f"  {k}: {v}")
        print("Type conflicts:",summary["type_conflicts"])
        print("CSV:",OUTPUT); print("Metadata:",META_OUT)
        print("Previous Universe and news files were not modified. No QUIK connection. No orders sent.")
        print("STATUS: INSTRUMENT MASTER CREATED — RUN QUALITY AUDIT")
        return 0
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {clean(exc,500)}",file=sys.stderr)
        print("No output should be treated as complete. Source files remain unchanged.",file=sys.stderr)
        print("No QUIK connection. No orders sent.",file=sys.stderr)
        print("STATUS: INSTRUMENT MASTER NOT CREATED",file=sys.stderr)
        return 1

if __name__=="__main__": raise SystemExit(main())
