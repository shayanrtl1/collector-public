# features_v2.py — features_vector_v2 contract + extractor + reproduction (v1 immutable)
import asyncio, os, json, hashlib
from urllib.parse import urlparse, unquote
from datetime import datetime, timezone
import asyncpg
from dotenv import load_dotenv
load_dotenv()

EXTRACTOR_VERSION="fv2_1"; SCHEMA_VERSION="2.0"
SUPPORTED={"helius":{"honeypot":False,"buy_tax":False,"sell_tax":False,"concentration":True,"holder_count":True},
           "goplus":{"honeypot":True,"buy_tax":True,"sell_tax":True,"concentration":True,"holder_count":True}}

def sec(value,provider,cap):
    if value is not None:
        return {"value":value,"status":"KNOWN","provider":provider,
                "extractor_version":EXTRACTOR_VERSION,"reason_code":None}
    st="NOT_ASSESSED" if SUPPORTED.get(provider,{}).get(cap) else "UNSUPPORTED"
    return {"value":None,"status":st,"provider":provider,
            "extractor_version":EXTRACTOR_VERSION,"reason_code":"PROVIDER_UNSUPPORTED" if st=="UNSUPPORTED" else "NOT_ASSESSED"}

def mkt(value):
    if value is not None:
        return {"value":value,"status":"KNOWN","reason_code":None}
    return {"value":None,"status":"UNKNOWN","reason_code":"MISSING_INPUT"}

def extract(r):
    prov=r["holder_data_source"] or ("helius" if r["chain_id"]=="solana" else "goplus")
    feats={
      "top10_holders_pct":sec(r["top10_holders_pct"],prov,"concentration"),
      "holder_count":sec(r["holder_count"],prov,"holder_count"),
      "is_honeypot":sec(r["is_honeypot"],prov,"honeypot"),
      "buy_tax":sec(r["buy_tax"],prov,"buy_tax"),
      "sell_tax":sec(r["sell_tax"],prov,"sell_tax"),
      "price_usd":mkt(r["price_usd_t0"]),
      "liquidity_usd":mkt(r["liquidity_usd_t0"]),
      "price_change_1h":mkt(r["price_change_1h_t0"]),
      "pair_age_minutes":mkt(r["pair_age_minutes"]),
    }
    raw={k:r[k] for k in ["top10_holders_pct","holder_count","is_honeypot","buy_tax","sell_tax",
                          "price_usd_t0","liquidity_usd_t0","price_change_1h_t0","pair_age_minutes"]}
    snap=hashlib.sha256(json.dumps(raw,sort_keys=True,default=str).encode()).hexdigest()[:16]
    return feats,snap

async def main():
    u=os.getenv("DATABASE_URL","").replace("postgresql+asyncpg://","postgresql://"); p=urlparse(u)
    c=await asyncpg.connect(host=p.hostname,port=p.port or 5432,user=unquote(p.username or ""),
        password=unquote(p.password or ""),database=p.path.lstrip("/"),ssl="require",timeout=60)
    await c.execute("""CREATE TABLE IF NOT EXISTS feature_vectors_v2(
        decision_id uuid PRIMARY KEY, feature_schema_version text, extractor_version text,
        computed_at timestamptz, input_snapshot_id text, features jsonb)""")
    rows=await c.fetch("""SELECT decision_id,chain_id,holder_data_source,top10_holders_pct,holder_count,
        is_honeypot,buy_tax,sell_tax,price_usd_t0,liquidity_usd_t0,price_change_1h_t0,pair_age_minutes
        FROM signals ORDER BY decision_at DESC LIMIT 300""")
    from collections import Counter
    cnt=Counter()
    for r in rows:
        feats,snap=extract(dict(r))
        for v in feats.values(): cnt[v["status"]]+=1
        await c.execute("""INSERT INTO feature_vectors_v2
            (decision_id,feature_schema_version,extractor_version,computed_at,input_snapshot_id,features)
            VALUES($1,$2,$3,$4,$5,$6) ON CONFLICT (decision_id) DO NOTHING""",
            r["decision_id"],SCHEMA_VERSION,EXTRACTOR_VERSION,datetime.now(timezone.utc),snap,json.dumps(feats))
    ok=0
    for r in rows[:5]:
        feats,snap=extract(dict(r))
        stored=await c.fetchrow("SELECT features,input_snapshot_id FROM feature_vectors_v2 WHERE decision_id=$1",r["decision_id"])
        ok += (json.loads(stored["features"])==feats and stored["input_snapshot_id"]==snap)
    print("status distribution:",dict(cnt))
    print(f"reproduction: {ok}/5 identical")
    await c.close(); print("FEATURES_V2 DONE (v1 untouched)")
asyncio.run(main())