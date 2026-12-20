#!/usr/bin/env python3
"""Read-only probe of MOEX ISS dividend endpoint for CORE39."""
import argparse, csv, json, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone
from pathlib import Path
CORE39 = ["AFKS","AFLT","ALRS","CHMF","FLOT","GAZP","GMKN","HEAD","IRAO","LKOH","MAGN","MGNT","MOEX","MTLR","MTSS","NLMK","NVTK","OZON","PHOR","PLZL","POSI","ROSN","RUAL","SBER","SBERP","SIBN","SMLT","SNGS","SNGSP","SPBE","SVCB","T","TATN","TATNP","TRNFP","VKCO","VTBR","X5","YDEX"]
BASE = "https://iss.moex.com/iss/securities/{secid}/dividends.json"
def fetch(secid, timeout=20):
    url=BASE.format(secid=urllib.parse.quote(secid,safe=""))+"?iss.meta=off&lang=en"
    req=urllib.request.Request(url,headers={"User-Agent":"ProjectAlpha-Research/0.1.3.3","Accept":"application/json"})
    try:
        with urllib.request.urlopen(req,timeout=timeout) as resp:
            payload=json.loads(resp.read().decode("utf-8")); block=payload.get("dividends") if isinstance(payload,dict) else None
            if isinstance(block,dict):
                cols=block.get("columns") or []; rows=block.get("data") or []
                return dict(symbol=secid,http_status=resp.status,status="DATA" if rows else "EMPTY_RESPONSE",endpoint=url,columns=cols,row_count=len(rows),payload=payload,error="")
            return dict(symbol=secid,http_status=resp.status,status="UNEXPECTED_SCHEMA",endpoint=url,columns=[],row_count=0,payload=payload,error="Missing dividends block")
    except urllib.error.HTTPError as e:
        return dict(symbol=secid,http_status=e.code,status="HTTP_ERROR",endpoint=url,columns=[],row_count=0,payload={"body_excerpt":e.read().decode("utf-8",errors="replace")[:2000]},error=str(e))
    except Exception as e:
        return dict(symbol=secid,http_status=None,status="REQUEST_ERROR",endpoint=url,columns=[],row_count=0,payload={},error=repr(e))
def main():
    p=argparse.ArgumentParser(); p.add_argument("--output-dir",required=True); p.add_argument("--delay-seconds",type=float,default=.25); p.add_argument("--timeout-seconds",type=int,default=20); a=p.parse_args()
    out=Path(a.output_dir); raw=out/"raw_responses"; raw.mkdir(parents=True,exist_ok=True); results=[]
    for i,s in enumerate(CORE39):
        r=fetch(s,a.timeout_seconds); (raw/f"{s}_dividends_response_v0133.json").write_text(json.dumps(r["payload"],ensure_ascii=False,indent=2),encoding="utf-8"); results.append(r)
        print(f"[{i+1:02d}/{len(CORE39)}] {s}: {r['status']} rows={r['row_count']} http={r['http_status']}")
        if i+1<len(CORE39): time.sleep(max(0,a.delay_seconds))
    with (out/"dividend_source_probe_summary_v0133.csv").open("w",newline="",encoding="utf-8-sig") as f:
        fields=["symbol","http_status","status","endpoint","row_count","error"]; w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows([{k:r[k] for k in fields} for r in results])
    with (out/"dividend_source_schema_v0133.csv").open("w",newline="",encoding="utf-8-sig") as f:
        fields=["symbol","column","http_status","status"]; w=csv.DictWriter(f,fieldnames=fields); w.writeheader()
        for r in results:
            for c in r["columns"]: w.writerow(dict(symbol=r["symbol"],column=c,http_status=r["http_status"],status=r["status"]))
    counts={}
    for r in results: counts[r["status"]]=counts.get(r["status"],0)+1
    summary=dict(package="PROJECT_ALPHA_DIVIDEND_SOURCE_PROBE_V0133",version="0.1.3.3",generated_utc=datetime.now(timezone.utc).isoformat(),symbols_expected=39,symbols_probed=len(results),status_counts=counts,total_rows_returned=sum(r["row_count"] for r in results),endpoint_template=BASE,price_adjustments_applied=0,total_return_calculated=False,missing_data_interpreted_as_zero=False,market_data_mutated=False,limitations=["Endpoint availability and response completeness must be assessed empirically.","An empty response is not proof of no historical dividends.","This probe does not independently verify payment dates, amounts, tax, currency, or completeness.","No total-return series or backtest eligibility is produced."])
    (out/"run_summary_v0133.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf-8")
    (out/"RUN_REPORT_DIVIDEND_SOURCE_PROBE_V0133.md").write_text("# Dividend Source Probe v0.1.3.3\n\n- Symbols probed: 39\n- Status counts: `"+json.dumps(counts)+"`\n- Rows returned: "+str(summary["total_rows_returned"])+"\n- No price adjustment, total-return calculation, zero-imputation, or source mutation.\n\n`DATA` is not a completeness guarantee. `EMPTY_RESPONSE` is not evidence of no dividends. Errors and schema mismatches remain explicit.\n",encoding="utf-8")
    print(json.dumps(summary,ensure_ascii=False,indent=2))
if __name__=="__main__": main()
