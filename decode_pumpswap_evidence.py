# decode_pumpswap_evidence.py -- READ-ONLY. No DB writes.
# Part A: decode discriminators from raw events already stored in DB (zero RPC)
# Part B: empirically locate base_mint/quote_mint offsets in pool account state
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

NAMES = ["create_config","update_config","create_pool","deposit","withdraw",
         "buy","sell","collect_creator_fee","set_creator","buy_exact_quote_in",
         "sell_exact_in","set_coin_creator","admin_set_coin_creator",
         "migrate_pool_coin_creator","initialize","swap",
         "add_liquidity","remove_liquidity"]
TARGETS = {hashlib.sha256(("global:"+n).encode()).digest()[:8].hex(): n for n in NAMES}

def b58d(s):
    n = 0
    for ch in s:
        n = n * 58 + B58.index(ch)
    pad = len(s) - len(s.lstrip('1'))
    body = n.to_bytes((n.bit_length()+7)//8, 'big') if n else b''
    return b'\x00'*pad + body

def b58e(b):
    n = int.from_bytes(b, 'big'); s = ''
    while n:
        n, r = divmod(n, 58); s = B58[r] + s
    pad = 0
    for ch in b:
        if ch == 0: pad += 1
        else: break
    return '1'*pad + s

async def rpc(hx, method, params):
    url = "https://mainnet.helius-rpc.com/?api-key=" + kp.get_next_key()
    r = await hx.post(url, json={"jsonrpc":"2.0","id":1,"method":method,"params":params}, timeout=60.0)
    j = r.json()
    if "error" in j:
        raise RuntimeError(str(j["error"])[:200])
    return j.get("result")

def pump_ix(raw):
    out = []
    msg = (raw.get("transaction") or {}).get("message") or {}
    for i in msg.get("instructions") or []:
        if i.get("programId") == PUMP:
            out.append(("top", i))
    for g in (raw.get("meta") or {}).get("innerInstructions") or []:
        for i in g.get("instructions") or []:
            if i.get("programId") == PUMP:
                out.append(("inner", i))
    return out

async def main():
    u = os.getenv("DATABASE_URL","").replace("postgresql+asyncpg://","postgresql://")
    p = urlparse(u)
    c = await asyncpg.connect(host=p.hostname, port=p.port or 5432,
        user=unquote(p.username or ""), password=unquote(p.password or ""),
        database=p.path.lstrip("/"), ssl="require", timeout=60)

    print("=== PART A: decode stored raw events (zero RPC) ===")
    rows = await c.fetch("""
        SELECT source_event_signature AS sig, raw_event_reference AS raw
        FROM universe_b_pools ORDER BY first_seen_at DESC LIMIT 10
    """)
    for r in rows:
        raw = r["raw"]
        if isinstance(raw, str):
            import json; raw = json.loads(raw)
        found = pump_ix(raw)
        if not found:
            print("  " + r["sig"][:12] + "  [no PumpSwap ix]")
            continue
        for kind, i in found:
            data = i.get("data") or ""
            if not data:
                print("  " + r["sig"][:12] + "  " + kind + "  [no data field]")
                continue
            b = b58d(data)
            disc = b[:8].hex()
            print("  " + r["sig"][:12] + "  " + kind.ljust(5) +
                  "  disc=" + disc +
                  "  name=" + TARGETS.get(disc, "UNKNOWN") +
                  "  bytes=" + str(len(b)) +
                  "  acc=" + str(len(i.get("accounts") or [])))
    print()

    print("=== PART B: locate mint offsets in pool account state ===")
    pools = await c.fetch("""
        SELECT p.pair_address, t.token_address
        FROM pairs p JOIN tokens t ON p.token_id = t.token_id
        WHERE p.dex_id = 'pumpswap'
        ORDER BY p.first_seen_at DESC LIMIT 3
    """)
    await c.close()

    async with httpx.AsyncClient(timeout=60.0) as hx:
        for n, pr in enumerate(pools, 1):
            addr, known_base = pr["pair_address"], pr["token_address"]
            print("[pool " + str(n) + "] " + addr)
            print("  known_base_mint (from DB) = " + known_base)
            try:
                v = await rpc(hx, "getAccountInfo", [addr, {"encoding":"base64"}])
                if not v:
                    print("  [!!] account not found"); continue
                data = base64.b64decode(v["data"][0])
                print("  owner=" + str(v.get("owner")) + "  data_len=" + str(len(data)))
                print("  disc8=" + data[:8].hex())
                hits = []
                for off in range(0, len(data) - 31):
                    pk = b58e(data[off:off+32])
                    if pk == known_base:
                        hits.append((off, "BASE_MINT_MATCH_DB"))
                    elif pk == WSOL:
                        hits.append((off, "WSOL"))
                    elif pk == USDC:
                        hits.append((off, "USDC"))
                if hits:
                    for off, tag in hits:
                        print("    offset " + str(off).rjust(3) + " -> " + tag)
                else:
                    print("    [??] no known mint found at any offset")
                if n == 1:
                    print("  --- full hex (first 240 bytes) ---")
                    print("  " + data[:240].hex())
            except Exception as e:
                print("  [!!] " + type(e).__name__ + ": " + str(e)[:180])
            print()

    print("=== EVIDENCE DECODE DONE (no writes) ===")

if __name__ == "__main__":
    asyncio.run(main())