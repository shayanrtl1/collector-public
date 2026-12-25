# probe_universe_b_identity_audit.py -- READ-ONLY DB. Local cache only.
import asyncio, os, base64, time, json
from urllib.parse import urlparse, unquote
from collections import Counter
import httpx, asyncpg
from dotenv import load_dotenv
load_dotenv()
from src.security.key_pool import HeliusKeyPool

PUMP = "pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA"
POOL_LEN, BASE_OFF, SLICE_LEN = 301, 43, 64
WSOL = "So11111111111111111111111111111111111111112"
USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
USDT = "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB"
KNOWN = {WSOL, USDC, USDT}
MAX_PAGES, TIME_BUDGET = 150, 150.0
CACHE_DIR = "data_backup"
CACHE = os.path.join(CACHE_DIR, "ub_pools_cache.json")
B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
kp = HeliusKeyPool()

def b58e(b):
    n = int.from_bytes(b,'big'); s=''
    while n:
        n, r = divmod(n,58); s = B58[r]+s
    pad = 0
    for ch in b:
        if ch == 0: pad += 1
        else: break
    return '1'*pad + s

async def rpc(hx, method, params):
    url = "https://mainnet.helius-rpc.com/?api-key=" + kp.get_next_key()
    r = await hx.post(url, json={"jsonrpc":"2.0","id":1,"method":method,"params":params}, timeout=120.0)
    j = r.json()
    if "error" in j: raise RuntimeError(str(j["error"])[:250])
    return j.get("result")

def classify(a, b):
    ia, ib = a in KNOWN, b in KNOWN
    if ia and not ib: return "QUOTE_AT_43", b, a
    if ib and not ia: return "QUOTE_AT_75", a, b
    if ia and ib:     return "BOTH_QUOTES", None, None
    return "AMBIGUOUS", None, None

async def scan():
    pools = {}; key = None; pages = 0; t0 = time.time(); stop = "max_pages"
    async with httpx.AsyncClient(timeout=120.0) as hx:
        while pages < MAX_PAGES:
            if time.time()-t0 > TIME_BUDGET: stop="time_budget"; break
            cfg = {"encoding":"base64","filters":[{"dataSize":POOL_LEN}],
                   "dataSlice":{"offset":BASE_OFF,"length":SLICE_LEN},
                   "limit":1000,"withContext":True}
            if key: cfg["paginationKey"] = key
            res = await rpc(hx, "getProgramAccountsV2", [PUMP, cfg])
            val = res.get("value") if isinstance(res,dict) and "value" in res else res
            val = val or {}
            accs = val.get("accounts") or []
            key = val.get("paginationKey")
            for a in accs:
                raw = (a.get("account") or {}).get("data")
                if not raw or not raw[0]: continue
                d = base64.b64decode(raw[0])
                if len(d) != SLICE_LEN: continue
                pools[a["pubkey"]] = [b58e(d[0:32]), b58e(d[32:64])]
            pages += 1
            if not key: stop="complete"; break
    print("scan: pages=" + str(pages) + " pools=" + str(len(pools)) +
          " elapsed=" + format(time.time()-t0,".1f") + "s stop=" + stop)
    return pools

async def main():
    if os.path.exists(CACHE):
        pools = json.load(open(CACHE, encoding="utf-8"))
        print("cache loaded: pools=" + str(len(pools)))
    else:
        pools = await scan()
        os.makedirs(CACHE_DIR, exist_ok=True)
        json.dump(pools, open(CACHE,"w",encoding="utf-8"))
        print("cache written (local only): " + CACHE)
    print()

    u = os.getenv("DATABASE_URL","").replace("postgresql+asyncpg://","postgresql://")
    p = urlparse(u)
    c = await asyncpg.connect(host=p.hostname, port=p.port or 5432,
        user=unquote(p.username or ""), password=unquote(p.password or ""),
        database=p.path.lstrip("/"), ssl="require", timeout=60)
    rows = await c.fetch("""SELECT p.pair_address, t.token_address
                            FROM pairs p JOIN tokens t ON p.token_id=t.token_id
                            WHERE p.dex_id='pumpswap'""")
    tk = await c.fetch("SELECT token_address FROM tokens WHERE token_address NOT LIKE '0x%'")
    await c.close()
    truth = {r["pair_address"]: r["token_address"] for r in rows}
    db_lower = {r["token_address"].lower() for r in tk}
    lower_rows = sum(1 for r in tk if r["token_address"] == r["token_address"].lower())
    print("=== UNIVERSE A SOLANA ADDRESS HYGIENE ===")
    print("  solana_like_tokens=" + str(len(tk)) + "  all_lowercase=" + str(lower_rows))
    print()

    freq = Counter()
    for a,b in pools.values():
        freq[a] += 1; freq[b] += 1

    cls = Counter(); exact=case_only=real=unres=0
    real_ex=[]; unres_ex=[]
    for pk,(a,b) in pools.items():
        k,tok,q = classify(a,b)
        cls[k] += 1
        if pk not in truth: continue
        exp = truth[pk]
        if tok is None:
            unres += 1
            if len(unres_ex)<8: unres_ex.append((pk,a,b,freq[a],freq[b]))
            continue
        if tok == exp: exact += 1
        elif tok.lower() == exp.lower(): case_only += 1
        else:
            real += 1
            if len(real_ex)<8: real_ex.append((pk,tok,exp))

    print("=== GROUND-TRUTH GATE ===")
    print("  overlap=" + str(exact+case_only+real+unres))
    print("  EXACT_MATCH        = " + str(exact))
    print("  CASE_ONLY_MISMATCH = " + str(case_only) + "   (decoder OK, DB lowercase)")
    print("  REAL_MISMATCH      = " + str(real) + "   <-- MUST BE 0")
    print("  UNRESOLVABLE       = " + str(unres))
    for pk,got,exp in real_ex:
        print("    REAL " + pk + "\n      derived=" + got + "\n      expect =" + exp)
    print()

    print("=== TOP 20 MINTS BY FREQUENCY (quote candidates) ===")
    for m,n in freq.most_common(20):
        tag = "KNOWN_QUOTE" if m in KNOWN else ("IN_DB" if m.lower() in db_lower else "NOT_IN_DB")
        print("  n=" + str(n).rjust(6) + "  " + m + "  " + tag)
    print()

    print("=== UNRESOLVABLE EXAMPLES (with mint frequency) ===")
    for pk,a,b,fa,fb in unres_ex:
        print("  " + pk)
        print("    43=" + a + "  freq=" + str(fa) + ("  KNOWN" if a in KNOWN else ""))
        print("    75=" + b + "  freq=" + str(fb) + ("  KNOWN" if b in KNOWN else ""))
    print()
    print("=== IDENTITY AUDIT DONE (no DB writes) ===")

if __name__ == "__main__":
    asyncio.run(main())