# archive_export.py — consistent-snapshot Parquet archive + manifest (NO retention/pruning)
import asyncio, os, json, hashlib
from pathlib import Path
from urllib.parse import urlparse, unquote
from datetime import datetime, timezone
import asyncpg, pandas as pd
from dotenv import load_dotenv
load_dotenv()

OUT = Path(r"E:\coin-one\data_backup\archive_parquet")
TABLES = ["tokens","pairs","signals","outcomes","outcome_revisions","price_ticks",
          "re_evaluation_queue","security_field_corrections","concentration_probes",
          "concentration_audits","capability_matrix_snapshot","orphan_audit","feature_vectors_v2"]

def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()

async def main():
    u=os.getenv("DATABASE_URL","").replace("postgresql+asyncpg://","postgresql://"); p=urlparse(u)
    c=await asyncpg.connect(host=p.hostname,port=p.port or 5432,user=unquote(p.username or ""),
        password=unquote(p.password or ""),database=p.path.lstrip("/"),ssl="require",timeout=120)
    OUT.mkdir(parents=True, exist_ok=True)
    manifest={"exported_at":datetime.now(timezone.utc).isoformat(),"schema_version":"1.0",
              "isolation":"REPEATABLE READ READ ONLY (shared snapshot)","tables":[]}
    async with c.transaction(isolation="repeatable_read", readonly=True):
        snap=await c.fetchval("SELECT txid_current()")
        manifest["snapshot_id"]=str(snap)
        for t in TABLES:
            if not await c.fetchval("SELECT to_regclass($1)", f"public.{t}"): continue
            rows=[dict(r) for r in await c.fetch(f'SELECT * FROM "{t}"')]
            df=pd.DataFrame(rows)
            tdir=OUT/t; tdir.mkdir(parents=True,exist_ok=True)
            files=[]
            if t=="price_ticks" and len(df) and "observed_at" in df:
                df["observed_at"]=pd.to_datetime(df["observed_at"],utc=True)
                for (y,m),g in df.groupby([df.observed_at.dt.year, df.observed_at.dt.month]):
                    fp=tdir/f"year={y}/month={m:02d}"; fp.mkdir(parents=True,exist_ok=True)
                    f=fp/"part-000.parquet"; g.drop(columns=["observed_at"]).assign(observed_at=g.observed_at).to_parquet(f,index=False)
                    files.append(f)
            else:
                f=tdir/"part-000.parquet"; df.to_parquet(f,index=False); files.append(f)
            manifest["tables"].append({"table":t,"rows":len(df),
                "files":[{"path":str(f.relative_to(OUT)),"sha256":sha(f),"bytes":f.stat().st_size} for f in files],
                "restore_test":"pending"})
            print(f"{t:28s} rows={len(df):7d} files={len(files)}")
    (OUT/"manifest.json").write_text(json.dumps(manifest,indent=2))
    await c.close()
    print("ARCHIVE DONE (no pruning) ->", OUT)
asyncio.run(main())