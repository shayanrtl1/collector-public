import asyncio, os, json
from urllib.parse import urlparse, unquote
import asyncpg
from dotenv import load_dotenv
load_dotenv()
async def main():
    u=os.getenv("DATABASE_URL","").replace("postgresql+asyncpg://","postgresql://"); p=urlparse(u)
    c=await asyncpg.connect(host=p.hostname,port=p.port or 5432,user=unquote(p.username or ""),
        password=unquote(p.password or ""),database=p.path.lstrip("/"),ssl="require",timeout=60)
    await c.execute("ALTER TABLE concentration_audits ADD COLUMN IF NOT EXISTS adjusted_top10_pct float8")
    r=await c.fetchrow("SELECT audit_id,top_holders FROM concentration_audits WHERE symbol='49ers' ORDER BY audit_at DESC LIMIT 1")
    h=json.loads(r["top_holders"]) if isinstance(r["top_holders"],str) else r["top_holders"]
    exc=sum(x["pct"] for x in h if x["pool_match"] or x["amm"] or x["pda"])
    elig=100-exc
    rem=sorted([x["pct"] for x in h if not(x["pool_match"] or x["amm"] or x["pda"])],reverse=True)[:10]
    adj=sum(rem)/elig*100 if elig>0 else None
    await c.execute("UPDATE concentration_audits SET adjusted_top10_pct=$1 WHERE audit_id=$2",adj,r["audit_id"])
    print(f"49ers excluded={exc:.2f}% eligible={elig:.2f}% adjusted_top10={adj:.2f}%")
    await c.close()
asyncio.run(main())