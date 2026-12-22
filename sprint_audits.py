# sprint_audits.py — Sprint: 49ers audit + orphan audit + capability-aware logic + counterfactual
import asyncio, os, json
from urllib.parse import urlparse, unquote
from datetime import datetime, timezone
import httpx, asyncpg
from dotenv import load_dotenv
load_dotenv()
from src.security.key_pool import HeliusKeyPool

SUPPORTED = {  # provider -> capability -> supported?
    "helius": {"honeypot": False, "buy_tax": False, "sell_tax": False,
               "concentration": True, "holder_count": True},
    "goplus": {"honeypot": True, "buy_tax": True, "sell_tax": True,
               "concentration": True, "holder_count": True},
}
KNOWN_AMM = {"5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1": "RAYDIUM_AMM_V4_AUTHORITY",
             "1nc1nerator11111111111111111111111111111111": "INCINERATOR_BURN"}
SYS = "11111111111111111111111111111111"

def classify(provider, cap, value, error=None, applicable=True):
    if error: return "ERROR"
    if not applicable: return "NOT_APPLICABLE"
    if value is not None: return "SUPPORTED_AND_ASSESSED"
    return "NOT_ASSESSED" if SUPPORTED.get(provider, {}).get(cap) else "UNSUPPORTED"

def scenario_tests():
    t = [
        (classify("helius", "buy_tax", None) == "UNSUPPORTED"),
        (classify("goplus", "buy_tax", None) == "NOT_ASSESSED"),
        (classify("goplus", "buy_tax", 0.0) == "SUPPORTED_AND_ASSESSED"),
        (classify("helius", "concentration", 27.4) == "SUPPORTED_AND_ASSESSED"),
        (classify("goplus", "honeypot", None, error="rpc") == "ERROR"),
        (classify("helius", "buy_tax", None, applicable=False) == "NOT_APPLICABLE"),
    ]
    print("scenario tests:", "PASS" if all(t) else f"FAIL {t}")

async def main():
    scenario_tests()
    u = os.getenv("DATABASE_URL", "").replace("postgresql+asyncpg://", "postgresql://")
    p = urlparse(u)
    c = await asyncpg.connect(host=p.hostname, port=p.port or 5432, user=unquote(p.username or ""),
                              password=unquote(p.password or ""), database=p.path.lstrip("/"),
                              ssl="require", timeout=60)
    await c.execute("""CREATE TABLE IF NOT EXISTS concentration_audits(
        audit_id uuid PRIMARY KEY DEFAULT gen_random_uuid(), audit_at timestamptz DEFAULT now(),
        symbol text, token_address text, pair_address text, top_holders jsonb,
        vault_evidence jsonb, conclusion text)""")
    await c.execute("""CREATE TABLE IF NOT EXISTS orphan_audit(
        tick_id text, token_id text, pair_id text, observed_at text, source text,
        orphan_reason text)""")

    # ---- 49ers manual audit ----
    row = await c.fetchrow("""SELECT token_address, pair_address FROM signals
        WHERE chain_id='solana' AND symbol='49ers' ORDER BY decision_at DESC LIMIT 1""")
    kp = HeliusKeyPool(); key = kp.get_next_key()
    base = f"https://mainnet.helius-rpc.com/?api-key={key}"
    async with httpx.AsyncClient(timeout=30) as hx:
        per, cursor, pages = {}, None, 0
        while pages < 20:
            r = await hx.post(base, json={"jsonrpc":"2.0","id":1,"method":"getTokenAccounts",
                "params":{"mint":row["token_address"],"limit":1000,"cursor":cursor}})
            res = (r.json().get("result") or {}); accs = res.get("token_accounts") or []
            for a in accs:
                amt = float(a.get("amount",0)); o = a.get("owner")
                if amt>0 and o: per[o]=per.get(o,0)+amt
            cursor = res.get("cursor"); pages+=1
            if not cursor: break
        total = sum(per.values())
        top = sorted(per.items(), key=lambda kv: kv[1], reverse=True)[:20]
        owners = [o for o,_ in top]
        mr = await hx.post(base, json={"jsonrpc":"2.0","id":1,"method":"getMultipleAccounts",
            "params":[owners, {"encoding":"jsonParsed"}]})
        vals = ((mr.json().get("result") or {}).get("value")) or []
        prog = {o:(v or {}).get("owner","") for o,v in zip(owners,vals)}
        holders, evidence = [], []
        for o,a in top:
            pct = a/total*100
            is_pool = (o==row["pair_address"]); is_amm = o in KNOWN_AMM
            is_pda = prog.get(o,"")!=SYS
            holders.append({"owner":o,"pct":round(pct,3),"program":prog.get(o),
                            "pool_match":is_pool,"amm":is_amm,"pda":is_pda})
            if is_pool or is_amm or is_pda:
                evidence.append({"owner":o,"pct":round(pct,3),
                                 "reason":"POOL_AUTHORITY_MATCH" if is_pool else
                                          KNOWN_AMM.get(o,"PROGRAM_OWNED_PDA")})
        concl = ("B: vault/program accounts found -> recompute adjusted" if evidence
                 else "A: no vault evidence in top-20 -> concentration genuine (manual confirm)")
        await c.execute("""INSERT INTO concentration_audits
            (symbol,token_address,pair_address,top_holders,vault_evidence,conclusion)
            VALUES($1,$2,$3,$4,$5,$6)""", "49ers", row["token_address"], row["pair_address"],
            json.dumps(holders), json.dumps(evidence), concl)
        print("\n=== 49ers TOP-20 ===")
        for h in holders: print(f"{h['owner']}  {h['pct']:7.3f}%  pool={h['pool_match']} amm={h['amm']} pda={h['pda']}")
        print("conclusion:", concl)

    # ---- orphan audit ----
    orph = await c.fetch("""SELECT p.tick_id::text tid, p.token_id::text tok, p.pair_id::text pair,
        p.observed_at::text obs, p.source FROM price_ticks p
        LEFT JOIN tokens t ON p.token_id=t.token_id WHERE t.token_id IS NULL""")
    from collections import Counter
    reasons = Counter()
    for r in orph:
        reason = "NULL_TOKEN_ID" if r["tok"] is None else "TOKEN_MISSING"
        reasons[reason]+=1
        await c.execute("INSERT INTO orphan_audit VALUES($1,$2,$3,$4,$5,$6)",
                        r["tid"], r["tok"], r["pair"], r["obs"], r["source"], reason)
    print("\n=== ORPHAN REASONS ===", dict(reasons))

    # ---- capability status matrix ----
    print("\n=== CAPABILITY STATUS (T0) ===")
    for ch, prov in [("solana","helius"),("bsc","goplus"),("ethereum","goplus"),("base","goplus")]:
        for cap, col in [("honeypot","is_honeypot"),("buy_tax","buy_tax"),("sell_tax","sell_tax"),
                         ("concentration","top10_holders_pct"),("holder_count","holder_count")]:
            a = await c.fetchval(f"SELECT COUNT({col}) FROM signals WHERE chain_id=$1 AND evaluation_stage='T0'", ch)
            n = await c.fetchval("SELECT COUNT(*) FROM signals WHERE chain_id=$1 AND evaluation_stage='T0'", ch)
            null_status = "NOT_ASSESSED" if SUPPORTED[prov][cap] else "UNSUPPORTED"
            print(f"{ch:9s} {cap:14s} assessed={a:5d} {null_status}={n-a:5d}")

    cf = await c.fetchrow("""SELECT COUNT(*) FILTER (WHERE status='UNVERIFIED'
        AND COALESCE(jsonb_array_length(reject_reasons::jsonb),0)=0
        AND holder_count>=3 AND top10_holders_pct IS NOT NULL) AS potentially_assessable
        FROM signals WHERE chain_id='solana' AND evaluation_stage='T0'""")
    print("\npotentially assessable (NOT approvable):", cf["potentially_assessable"])
    await c.close(); print("SPRINT AUDITS DONE")

asyncio.run(main())