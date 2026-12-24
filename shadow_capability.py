# shadow_capability.py — Shadow Mode: record capability per decision, NO effect on decision
import asyncio, os, json
from urllib.parse import urlparse, unquote
from datetime import datetime, timezone
import asyncpg
from dotenv import load_dotenv
load_dotenv()
EV="cap_shadow_v1"
SUP={"helius":{"honeypot":False,"buy_tax":False,"sell_tax":False,"concentration":True,"holder_count":True},
     "goplus":{"honeypot":True,"buy_tax":True,"sell_tax":True,"concentration":True,"holder_count":True}}
def classify(prov,cap,val):
    if val is not None: return "SUPPORTED_AND_ASSESSED"
    return "NOT_ASSESSED" if SUP.get(prov,{}).get(cap) else "UNSUPPORTED"
async def main():
    u=os.getenv("DATABASE_URL","").replace("postgresql+asyncpg://","postgresql://"); p=urlparse(u)
    c=await asyncpg.connect(host=p.hostname,port=p.port or 5432,user=unquote(p.username or ""),
        password=unquote(p.password or ""),database=p.path.lstrip("/"),ssl="require",timeout=60)
    await c.execute("""CREATE TABLE IF NOT EXISTS capability_shadow(
        decision_id uuid PRIMARY KEY, legacy_result text, evaluator_version text,
        computed_at timestamptz, capabilities jsonb)""")
    rows=await c.fetch("""SELECT decision_id,status,chain_id,holder_data_source,is_honeypot,buy_tax,
        sell_tax,top10_holders_pct,holder_count FROM signals ORDER BY decision_at DESC LIMIT 500""")
    from collections import Counter
    leg=Counter(); pot=0; tax_unsup=0; tax_not=0
    for r in rows:
        prov=r["holder_data_source"] or ("helius" if r["chain_id"]=="solana" else "goplus")
        caps={k:classify(prov,k,r[col]) for k,col in
              [("honeypot","is_honeypot"),("buy_tax","buy_tax"),("sell_tax","sell_tax"),
               ("concentration","top10_holders_pct"),("holder_count","holder_count")]}
        leg[r["status"]]+=1
        if r["status"]=="UNVERIFIED" and caps["concentration"]=="SUPPORTED_AND_ASSESSED" and caps["holder_count"]=="SUPPORTED_AND_ASSESSED":
            pot+=1
        tax_unsup += caps["buy_tax"]=="UNSUPPORTED"; tax_not += caps["buy_tax"]=="NOT_ASSESSED"
        await c.execute("""INSERT INTO capability_shadow VALUES($1,$2,$3,$4,$5)
            ON CONFLICT (decision_id) DO NOTHING""",
            r["decision_id"],r["status"],EV,datetime.now(timezone.utc),json.dumps(caps))
    print("legacy distribution:",dict(leg))
    print("UNVERIFIED w/ concentration+holders assessed (potentially assessable):",pot)
    print("buy_tax UNSUPPORTED:",tax_unsup," NOT_ASSESSED:",tax_not)
    await c.close(); print("SHADOW MODE DONE (no decision changes)")
asyncio.run(main())