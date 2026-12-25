# probe_universe_b_coverage_gap.py -- READ-ONLY. Why do 2613 Universe A pairs not match?
import asyncio, os, base64
from urllib.parse import urlparse, unquote
from collections import Counter
import httpx, asyncpg
from dotenv import load_dotenv
load_dotenv()
from src.security.key_pool import HeliusKeyPool

PUMP = "pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA"
POOL_DISC = "f19a6d0411b16dbc"
kp = HeliusKeyPool()

async def rpc(hx, method, params):
    url = "https://mainnet.helius-rpc.com/?api-key=" + kp.get_next_key()
    r = await hx.post(url, json={"jsonrpc":"2.0","id":1,"method":method,"params":params}, timeout=60.0)
    j = r.json()
    if "error" in j: raise RuntimeError(str(j["error"])[:200])
    return j.get("result")

async def main():
    u = os.getenv("DATABASE_URL","").replace("postgresql+asyncpg://","postgresql://")
    p = urlparse(u)
    c = await asyncpg.connect(host=p.hostname, port=p.port or 5432,
        user=unquote(p.username or ""), password=unquote(p.password or ""),
        database=p.path.lstrip("/"), ssl="require", timeout=60)

    tot = await c.fetchval("SELECT COUNT(*) FROM pairs WHERE dex_id='pumpswap'")
    low = await c.fetchval("""SELECT COUNT(*) FROM pairs WHERE dex_id='pumpswap'
                              AND pair_address = lower(pair_address)""")
    mat = await c.fetchval("""SELECT COUNT(*) FROM pairs p WHERE p.dex_id='pumpswap'
                              AND EXISTS (SELECT 1 FROM universe_b_pools u
                                          WHERE u.pool_address = p.pair_address)""")
    print("=== UNIVERSE A (pumpswap) ===")
    print("  total=" + str(tot) + "  matched_in_UB=" + str(mat) +
          "  unmatched=" + str(tot-mat) + "  all_lowercase=" + str(low))
    print()

    q = """SELECT p.pair_address, p.first_seen_at
           FROM pairs p WHERE p.dex_id='pumpswap'
             AND NOT EXISTS (SELECT 1 FROM universe_b_pools u
                             WHERE u.pool_address = p.pair_address)
           ORDER BY p.first_seen_at {d} LIMIT 8"""
    newest = await c.fetch(q.format(d="DESC"))
    oldest = await c.fetch(q.format(d="ASC"))
    sizes = await c.fetch("""SELECT account_data_len, COUNT(*) n FROM universe_b_pools
                           GROUP BY 1 ORDER BY n DESC""")
    await c.close()
    print("=== UB account_data_len distribution ===")
    for r in sizes: print("  len=" + str(r["account_data_len"]) + "  n=" + str(r["n"]))
    print()

    owners = Counter(); lens = Counter(); discs = Counter()
    async with httpx.AsyncClient(timeout=60.0) as hx:
        for label, rows in (("NEWEST", newest), ("OLDEST", oldest)):
            print("=== " + label + " UNMATCHED Universe A pairs ===")
            for r in rows:
                addr = r["pair_address"]
                try:
                    res = await rpc(hx, "getAccountInfo", [addr, {"encoding":"base64"}])
                    v = (res or {}).get("value")
                except Exception as e:
                    print("  " + addr[:14] + "  [rpc err] " + str(e)[:110]); continue
                if not v:
                    print("  " + addr[:14] + "  NOT_AN_ACCOUNT"); owners["NOT_AN_ACCOUNT"] += 1; continue
                raw = v.get("data")
                d = base64.b64decode(raw[0]) if raw and raw[0] else b""
                own = v.get("owner"); ln = len(d); dc = d[:8].hex() if d else "-"
                owners[own] += 1; lens[ln] += 1; discs[dc] += 1
                print("  " + addr[:14] + "  seen=" + str(r["first_seen_at"])[:19])
                print("      owner_is_pump=" + str(own == PUMP) + "  len=" + str(ln) +
                      "  disc=" + dc + ("  POOL_DISC" if dc == POOL_DISC else "  OTHER_DISC"))
                if own != PUMP: print("      owner=" + str(own))
            print()

    print("=== AGGREGATE ===")
    print("  owners: " + str(dict(owners)))
    print("  data_lens: " + str(dict(lens)))
    print("  discs: " + str(dict(discs)))
    print()
    print("=== COVERAGE GAP PROBE DONE (no writes) ===")

if __name__ == "__main__":
    asyncio.run(main())