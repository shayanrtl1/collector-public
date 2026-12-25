# universe_b_collector_v3.py
# Universe B: PumpSwap pool identity via account-state enumeration.
# Independent of Universe A. Writes ONLY to universe_b_pools.
import asyncio, os, base64, time, uuid
from urllib.parse import urlparse, unquote
from datetime import datetime, timezone
from collections import Counter
import httpx, asyncpg
from dotenv import load_dotenv
load_dotenv()
from src.security.key_pool import HeliusKeyPool

PUMP = "pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA"
POOL_LEN, BASE_OFF, SLICE_LEN = 301, 43, 64
POOL_DISC_HEX = "f19a6d0411b16dbc"
WSOL = "So11111111111111111111111111111111111111112"
USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
USDT = "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB"
SETTLE = {WSOL, USDC, USDT}
MAX_PAGES, TIME_BUDGET, BATCH = 150, 300.0, 500
EXTRACTOR = "v3-state-snapshot"
B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
kp = HeliusKeyPool()
RUN_ID = uuid.uuid4()

def b58e(b):
    n = int.from_bytes(b,'big'); s=''
    while n:
        n, r = divmod(n,58); s = B58[r]+s
    pad = 0
    for ch in b:
        if ch == 0: pad += 1
        else: break
    return '1'*pad + s

DISC_B58 = b58e(bytes.fromhex(POOL_DISC_HEX))

async def rpc(hx, method, params):
    url = "https://mainnet.helius-rpc.com/?api-key=" + kp.get_next_key()
    r = await hx.post(url, json={"jsonrpc":"2.0","id":1,"method":method,"params":params}, timeout=120.0)
    j = r.json()
    if "error" in j: raise RuntimeError(str(j["error"])[:250])
    return j.get("result")

def classify(a, b):
    ia, ib = a in SETTLE, b in SETTLE
    if ia and not ib: return "SETTLEMENT_QUOTED", "RESOLVED", b, a, "VALID"
    if ib and not ia: return "SETTLEMENT_QUOTED", "RESOLVED", a, b, "VALID"
    if ia and ib:     return "BOTH_SETTLEMENT", "NO_NEW_TOKEN", None, None, "NO_NEW_TOKEN"
    return "TOKEN_TOKEN", "AMBIGUOUS", None, None, "TOKEN_TOKEN"

INSERT = """
INSERT INTO universe_b_pools (
  discovery_source, discovery_method, chain_id, dex_id, program_id,
  pool_address, base_token_address, quote_token_address,
  mint_at_43, mint_at_75, pair_type, identity_status,
  pool_created_at, pool_created_at_source, first_seen_at,
  source_event_signature, source_slot, discovery_run_id,
  validation_status, raw_event_reference, extractor_version,
  account_data_len, account_disc, scan_context_slot, scan_watermark_pubkey
) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,
          $16,$17,$18,$19,$20,$21,$22,$23,$24,$25)
ON CONFLICT (pool_address) DO NOTHING
"""

async def main():
    u = os.getenv("DATABASE_URL","").replace("postgresql+asyncpg://","postgresql://")
    p = urlparse(u)
    c = await asyncpg.connect(host=p.hostname, port=p.port or 5432,
        user=unquote(p.username or ""), password=unquote(p.password or ""),
        database=p.path.lstrip("/"), ssl="require", timeout=60)

    exist = {r["pool_address"] for r in await c.fetch("SELECT pool_address FROM universe_b_pools")}
    uni_a = {r["pair_address"] for r in await c.fetch("SELECT pair_address FROM pairs WHERE dex_id='pumpswap'")}
    print("existing_ub_rows=" + str(len(exist)) + "  universe_a_pumpswap=" + str(len(uni_a)))
    print("disc_filter_b58=" + DISC_B58)
    print("run_id=" + str(RUN_ID))
    print()

    pools = {}; key=None; pages=0; ctx=None; t0=time.time(); stop="max_pages"
    async with httpx.AsyncClient(timeout=120.0) as hx:
        while pages < MAX_PAGES:
            if time.time()-t0 > TIME_BUDGET: stop="time_budget"; break
            cfg = {"encoding":"base64",
                   "filters":[{"dataSize":POOL_LEN},
                              {"memcmp":{"offset":0,"bytes":DISC_B58}}],
                   "dataSlice":{"offset":BASE_OFF,"length":SLICE_LEN},
                   "limit":1000,"withContext":True}
            if key: cfg["paginationKey"]=key
            try:
                res = await rpc(hx,"getProgramAccountsV2",[PUMP,cfg])
            except Exception as e:
                print("[!!] page "+str(pages+1)+": "+str(e)[:220]); stop="error"; break
            val = res.get("value") if isinstance(res,dict) and "value" in res else res
            val = val or {}
            if isinstance(res,dict) and "context" in res:
                ctx = (res.get("context") or {}).get("slot")
            accs = val.get("accounts") or []
            key = val.get("paginationKey")
            for a in accs:
                raw=(a.get("account") or {}).get("data")
                if not raw or not raw[0]: continue
                d=base64.b64decode(raw[0])
                if len(d)!=SLICE_LEN: continue
                pools[a["pubkey"]]=(b58e(d[0:32]), b58e(d[32:64]))
            pages+=1
            if pages % 25 == 0:
                print("  page "+str(pages)+"  pools="+str(len(pools))+
                      "  elapsed="+format(time.time()-t0,".1f")+"s")
            if not key: stop="complete"; break

    watermark = max(pools) if pools else None
    print()
    print("scan: pages="+str(pages)+" pools="+str(len(pools))+
          " elapsed="+format(time.time()-t0,".1f")+"s stop="+stop+" ctx_slot="+str(ctx))
    print("watermark_pubkey="+str(watermark))
    print()

    now = datetime.now(timezone.utc)
    rows=[]; cls=Counter()
    for pk,(a,b) in pools.items():
        pt, ist, tok, q, vs = classify(a,b)
        cls[ist]+=1
        if pk in exist: continue
        rows.append(("UNIVERSE_B","ACCOUNT_STATE_SNAPSHOT","solana","pumpswap",PUMP,
                     pk, tok, q, a, b, pt, ist,
                     None,"UNKNOWN",now,
                     None,None,RUN_ID,
                     vs,None,EXTRACTOR,
                     POOL_LEN,POOL_DISC_HEX,ctx,watermark))

    dup = len(pools)-len(rows)
    print("to_insert="+str(len(rows))+"  duplicates_skipped="+str(dup))
    t1=time.time()
    for i in range(0,len(rows),BATCH):
        chunk=rows[i:i+BATCH]
        try:
            await c.executemany(INSERT, chunk)
        except Exception as e:
            print("[!!] batch "+str(i//BATCH+1)+": "+type(e).__name__+": "+str(e)[:220])
            break
        if (i//BATCH+1) % 20 == 0:
            print("  inserted "+str(min(i+BATCH,len(rows)))+"/"+str(len(rows)))
    print("insert_elapsed="+format(time.time()-t1,".1f")+"s")
    print()

    print("=== SUCCESS METRICS (architect criteria) ===")
    print("  pools_scanned      = "+str(len(pools)))
    print("  identity_classes   = "+str(dict(cls)))
    if pools:
        print("  identity_complete  = "+format(100.0*cls["RESOLVED"]/len(pools),".2f")+"%")
        print("  duplicate_rate     = "+format(100.0*dup/len(pools),".2f")+"%")
    inter = set(pools) & uni_a
    print("  overlap_with_A     = "+str(len(inter)))
    print("  B_only             = "+str(len(pools)-len(inter)))
    print()
    for r in await c.fetch("""SELECT identity_status, validation_status, COUNT(*) n
                              FROM universe_b_pools WHERE discovery_run_id=$1
                              GROUP BY 1,2 ORDER BY n DESC""", RUN_ID):
        print("  DB: "+str(r["identity_status"])+" | "+str(r["validation_status"])+" | "+str(r["n"]))
    tot = await c.fetchval("SELECT COUNT(*) FROM universe_b_pools")
    print("  total_ub_rows="+str(tot))
    await c.close()
    print()
    print("=== UNIVERSE B COLLECTOR v3 DONE ===")

if __name__ == "__main__":
    asyncio.run(main())