#!/usr/bin/env python3
# PROJECT ALPHA — local historical data inventory v0.1; no network/QUIK/orders.
from pathlib import Path
from datetime import datetime
import argparse, json, re, zipfile, sys
import pandas as pd
TIME={'datetime','timestamp','time','date_time','tradetime','begin','end','moment','tradedate','tradedatetime','localtime','ts','date'}
SYMBOL={'symbol','ticker','secid','security','securityid','shortname','instrument','code','security_code'}
DATE={'date','tradedate','tradingdate','businessdate'}; CLOCK={'time','tradetime','clock','timeofday'}
def norm(x): return re.sub(r'[^a-z0-9]+','',str(x).replace('\\ufeff','').lower())
def pick(cols, aliases):
 d={norm(c):c for c in cols}; return next((d[norm(a)] for a in aliases if norm(a) in d),None)
def header(p):
 for enc in ('utf-8-sig','cp1251','utf-16'):
  try: return pd.read_csv(p,nrows=0,encoding=enc).columns.tolist(),enc
  except Exception: pass
 raise RuntimeError('Unsupported CSV header encoding')
def scan_csv(p,chunk):
 cols,enc=header(p); tc,sc,dc,cc=pick(cols,TIME),pick(cols,SYMBOL),pick(cols,DATE),pick(cols,CLOCK)
 if tc==dc and cc: tc=None
 use=list(dict.fromkeys(x for x in (tc,dc,cc,sc) if x))
 if not use: return {'status':'NO_DATE_OR_SYMBOL_COLUMNS','columns':'|'.join(map(str,cols))}
 n=good=bad=0; lo=hi=None; syms=set()
 for c in pd.read_csv(p,usecols=use,chunksize=chunk,encoding=enc,dtype=str,low_memory=False,on_bad_lines='skip'):
  n+=len(c)
  if sc and sc in c: syms.update(x for x in c[sc].dropna().astype(str).str.strip().unique() if x)
  raw=c[tc] if tc and tc in c else c[dc].fillna('').astype(str)+' '+c[cc].fillna('').astype(str) if dc and cc and dc in c and cc in c else c[dc] if dc and dc in c else None
  if raw is not None:
   dt=pd.to_datetime(raw,errors='coerce'); good+=int(dt.notna().sum()); bad+=int(dt.isna().sum())
   if dt.notna().any():
    a,b=dt.min(),dt.max(); lo=a if lo is None or a<lo else lo; hi=b if hi is None or b>hi else hi
 return {'status':'SCANNED','rows':n,'valid_datetime_rows':good,'invalid_datetime_rows':bad,'min_datetime':str(lo) if lo is not None else None,'max_datetime':str(hi) if hi is not None else None,'symbols_count':len(syms) if sc else None,'symbols_sample':';'.join(sorted(syms)[:80]),'time_column':tc or (f'{dc}+{cc}' if dc and cc else dc),'symbol_column':sc,'columns':'|'.join(map(str,cols))}
def main():
 a=argparse.ArgumentParser(); a.add_argument('--root',default=r'C:\New\TradingRobot\TradingRobotData'); a.add_argument('--output',default=r'C:\New\TradingRobot\Research\ALPHA_DataInventory_v01'); a.add_argument('--chunksize',type=int,default=200000); x=a.parse_args()
 root=Path(x.root); out=Path(x.output); out.mkdir(parents=True,exist_ok=True)
 if not root.exists(): print('ERROR: root not found:',root); sys.exit(2)
 files=[p for p in root.rglob('*') if p.is_file() and p.suffix.lower() in {'.csv','.zip','.parquet','.feather','.db','.sqlite','.sqlite3'}]; rows=[]
 for i,p in enumerate(files,1):
  try:
   s=p.stat(); r={'path':str(p),'name':p.name,'extension':p.suffix.lower(),'size_bytes':s.st_size,'modified_local':datetime.fromtimestamp(s.st_mtime).isoformat(timespec='seconds')}
   if p.suffix.lower()=='.csv': r.update(scan_csv(p,x.chunksize))
   elif p.suffix.lower()=='.zip':
    with zipfile.ZipFile(p) as z:
     m=[q for q in z.infolist() if not q.is_dir()]; cs=[q for q in m if q.filename.lower().endswith('.csv')]; r.update({'status':'ZIP_INDEXED','archive_members':len(m),'csv_members':len(cs),'archive_csv_uncompressed_bytes':sum(q.file_size for q in cs),'archive_csv_sample':';'.join(q.filename for q in cs[:100])})
   else: r['status']='METADATA_ONLY_NONCSV'
   rows.append(r); print(f'[{i}/{len(files)}] {p.name}: {r.get("status")}')
  except Exception as e: rows.append({'path':str(p),'name':p.name,'status':'ERROR','error':repr(e)}); print('ERROR',p,e)
 df=pd.DataFrame(rows); dest=out/'alpha_research_data_inventory_v01.csv'; df.to_csv(dest,index=False,encoding='utf-8-sig')
 report=['# PROJECT ALPHA — Data Inventory v0.1','',f'- Root: `{root}`',f'- Scan time: `{datetime.now().isoformat(timespec="seconds")}`',f'- Files: {len(files)}',f'- CSV scanned: {sum(r.get("extension")==".csv" for r in rows)}',f'- ZIP indexed: {sum(r.get("extension")==".zip" for r in rows)}',f'- Errors: {sum(r.get("status")=="ERROR" for r in rows)}','','| File | Rows | Symbols | From | To | Status |','|---|---:|---:|---|---|---|']
 for r in rows:
  if r.get('extension')=='.csv': report.append(f'| `{r.get("name","")}` | {r.get("rows","")} | {r.get("symbols_count","")} | {r.get("min_datetime","")} | {r.get("max_datetime","")} | {r.get("status","")} |')
 report+=['','ZIP contents are indexed but not extracted. Date parsing is heuristic; verify timezone and unusual formats.','Inventory does not certify quality, corporate-action adjustment, survivorship-bias controls, or tradability.','Full paths and columns are in alpha_research_data_inventory_v01.csv.']
 (out/'PROJECT_ALPHA_DATA_INVENTORY_V01.md').write_text('\\n'.join(report),encoding='utf-8'); meta={'status':'COMPLETED','root':str(root),'candidate_files':len(files),'errors':sum(r.get('status')=='ERROR' for r in rows),'output_csv':str(dest),'output_report':str(out/'PROJECT_ALPHA_DATA_INVENTORY_V01.md')}; (out/'alpha_research_data_inventory_v01.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8'); print(json.dumps(meta,ensure_ascii=False,indent=2))
if __name__=='__main__': main()
