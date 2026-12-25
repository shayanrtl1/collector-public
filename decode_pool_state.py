# decode_pool_state.py -- READ-ONLY. Locate mint offsets in PumpSwap pool state.
import asyncio, os, base64, hashlib
from urllib.parse import urlparse, unquote
import httpx, asyncpg
from dotenv import load_dotenv
load_dotenv()
from src.security.key_pool import HeliusKeyPool

PUMP = "pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA"
WSOL = "So11111111111111111111111111111111111111112"
USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
kp = HeliusKeyPool()

def b58e(b):
    n = int.from_bytes(b, 'big'); s = ''
    while n:
        n, r = divmod(n, 58); s = B58[r] + s
    pad = 0
    for ch in b:
        if ch == 0: pad += 1
        else: break
    return '1' * pad + s

def sh(ns, name):
    return hashlib.sha256((ns + ":" + name).encode()).digest()[:8].hex()

async def rpc(hx, method, params):
    url = "https://mainnet.helius-rpc.com/?api-key=" + kp.get_next_key()
    r = await hx.post(url, json={"jsonrpc":"2.0","id":1,"method":method,"params":params}, timeout=60.0)
    j = r.json()
    if "error" in j:
        raise RuntimeError(str(j["error"])[:200])
    return j.get("result")

async def main():
    print("=== Anchor convention cross-check ===")
    print("  global:sell               = " + sh("global","sell") + "  (observed 33e685a4017f83ad)")
    print("  global:buy_exact_quote_in = " + sh("global","buy_exact_quote_in") + "  (observed c62e1552b4d9e870)")
    print("  event:TradeEvent          = " + sh("event","TradeEvent") + "  (observed e445a52e51cb9a1d)")
    print("  global:create_pool        = " + sh("global","create_pool") + "  (TARGET, not yet observed)")
    print()

    u = os.getenv("DATABASE_URL","").replace("postgresql+asyncpg://","postgresql://")
    p = urlparse(u)
    c = await asyncpg.connect(host=p.hostname, port=p.port or 5432,
        user=unquote(p.username or ""), password=unquote(p.password or ""),
        database=p.path.lstrip("/"), ssl="require", timeout=60)
    pools = await c.fetch("""
        SELECT p.pair_address, t.token_address
        FROM pairs p JOIN tokens t ON p.token_id = t.token_id
        WHERE p.dex_id = 'pumpswap'
        ORDER BY p.first_seen_at DESC LIMIT 3
    """)
    await c.close()

    async with httpx.AsyncClient(timeout=60.0) as hx:
        for n, pr in enumerate(pools, 1):
            addr, known = pr["pair_address"], pr["token_address"]
            print("[pool " + str(n) + "] " + addr)
            print("  known_base_mint (DB) = " + known)
            try:
                res = await rpc(hx, "getAccountInfo", [addr, {"encoding":"base64"}])
                v = (res or {}).get("value")
                if not v:
                    print("  [!!] account not found on-chain")
                    print()
                    continue
                raw = v.get("data")
                if not raw:
                    print("  [!!] no data field; keys=" + str(list(v.keys())))
                    print()
                    continue
                data = base64.b64decode(raw[0])
                print("  owner=" + str(v.get("owner")) + "  data_len=" + str(len(data)))
                print("  disc8=" + data[:8].hex())
                hits = []
                for off in range(0, len(data) - 31):
                    pk = b58e(data[off:off+32])
                    if pk == known:
                        hits.append((off, "BASE_MINT_EXACT_MATCH_DB"))
                    elif pk.lower() == known.lower():
                        hits.append((off, "BASE_MINT_CASE_MISMATCH"))
                    elif pk == WSOL:
                        hits.append((off, "WSOL"))
                    elif pk == USDC:
                        hits.append((off, "USDC"))
                if hits:
                    for off, tag in hits:
                        print("    offset " + str(off).rjust(3) + " -> " + tag)
                else:
                    print("    [??] no known mint found at any offset")
                if len(data) >= 8:
                    print("  tail_u64(last 8 bytes) = " + str(int.from_bytes(data[-8:], 'little')))
                if n == 1:
                    print("  --- full hex ---")
                    h = data.hex()
                    for i in range(0, len(h), 128):
                        print("  " + str(i//2).rjust(4) + ": " + h[i:i+128])
            except Exception as e:
                print("  [!!] " + type(e).__name__ + ": " + str(e)[:180])
            print()

    print("=== POOL STATE DECODE DONE (no writes) ===")

if __name__ == "__main__":
    asyncio.run(main())