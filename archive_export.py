# archive_export.py — consistent-snapshot Parquet archive, CHUNKED (no retention)
import asyncio, os, json, hashlib
from pathlib import Path
from urllib.parse import urlparse, unquote
from datetime import datetime, timezone
import asyncpg, pandas as pd
from dotenv import load_dotenv
load_dotenv()
OUT = Path(r"C:\Users\USER\Coin one\data_backup\archive_parquet")
TABLES = ["tokens","pairs","signals","outcomes","outcome_revisions","price_ticks",
          "re_evaluation_queue","security_field_corrections","concentration_probes",
          "concentration_audits","capability_matrix_snapshot","orphan_audit","feature_vectors_v2"]
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
async def main():
    u=os.getenv("DATABASE_URL","").replace("postgresql+asyncpg://","postgresql://"); p=urlparse(u)
    c=await asyncpg.connect(host=p.hostname,port=p.port or 5432,user=unquote(p.username or ""),
        password=unquote(p.password or ""),database=p.path.lstrip("/"),ssl="require",
        timeout=120, command_timeout=600)
    OUT.mkdir(parents=True,exist_ok=True)
    man={"exported_at":datetime.now(timezone.utc).isoformat(),"schema_version":"1.1",
         "isolation":"REPEATABLE READ READ ONLY (shared snapshot, chunked)","tables":[]}
    async with c.transaction(isolation="repeatable_read", readonly=True):
        man["snapshot_id"]=str(await c.fetchval("SELECT txid_current()"))
        for t in TABLES:
            if not await c.fetchval("SELECT to_regclass($1)", f"public.{t}"): continue
            pk=(await c.fetchval("SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name=$1 ORDER BY ordinal_position LIMIT 1", t))
            rows=[]; last=None
            while True:
                if last is None:
                    ch=await c.fetch(f'SELECT * FROM "{t}" ORDER BY "{pk}" LIMIT 20000')
                else:
                    ch=await c.fetch(f'SELECT * FROM "{t}" WHERE "{pk}">$1 ORDER BY "{pk}" LIMIT 20000', last)
                if not ch: break
                rows += [dict(r) for r in ch]; last=ch[-1][pk]
            df=pd.DataFrame(rows); tdir=OUT/t; tdir.mkdir(parents=True,exist_ok=True); files=[]
            if t=="price_ticks" and len(df) and "observed_at" in df:
                df["observed_at"]=pd.to_datetime(df["observed_at"],utc=True)
                for (y,m),g in df.groupby([df.observed_at.dt.year,df.observed_at.dt.month]):
                    fp=tdir/f"year={y}/month={m:02d}"; fp.mkdir(parents=True,exist_ok=True)
                    f=fp/"part-000.parquet"; g.to_parquet(f,index=False); files.append(f)
            else:
                f=tdir/"part-000.parquet"; df.to_parquet(f,index=False); files.append(f)
            man["tables"].append({"table":t,"rows":len(df),
                "files":[{"path":str(f.relative_to(OUT)),"sha256":sha(f),"bytes":f.stat().st_size} for f in files],
                "restore_test":"pending"})
            print(f"{t:28s} rows={len(df):7d} files={len(files)}")
    (OUT/"manifest.json").write_text(json.dumps(man,indent=2))
    await c.close(); print("ARCHIVE DONE (chunked, no pruning) ->",OUT)
asyncio.run(main())