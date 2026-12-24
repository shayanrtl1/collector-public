import asyncio, os, json
from urllib.parse import urlparse, unquote
import httpx, asyncpg
from dotenv import load_dotenv
load_dotenv()
from src.security.key_pool import HeliusKeyPool
SYS="11111111111111111111111111111111"
KNOWN_AMM={"5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1"}
KNOWN_PROG={"675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8":"RAYDIUM_AMMv4",
 "CPMMoo8L3F4NbTegBCKVNunggL7H1ZpdTHKxQB5qKP1C":"RAYDIUM_CPMM",
 "pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfSXE":"PUMPSWAP",
 "6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P":"PUMP_FUN"}
async def main():
    u=os.getenv("DATABASE_URL","").replace("postgresql+asyncpg://","postgresql://"); p=urlparse(u)
    c=await asyncpg.connect(host=p.hostname,port=p.port or 5432,user=unquote(p.username or ""),
        password=unquote(p.password or ""),database=p.path.lstrip("/"),ssl="require",timeout=60)
    r=await c.fetchrow("SELECT token_address,pair_address FROM signals WHERE chain_id='solana' AND symbol='49ers' ORDER BY decision_at DESC LIMIT 1")
    kp=HeliusKeyPool(); base=f"https://mainnet.helius-rpc.com/?api-key={kp.get_next_key()}"
    async with httpx.AsyncClient(timeout=30) as hx:
        per={}; cur=None
        for _ in range(20):
            q={"jsonrpc":"2.0","id":1,"method":"getTokenAccounts","params":{"mint":r["token_address"],"limit":1000,"cursor":cur}}
            res=(await hx.post(base,json=q)).json().get("result") or {}
            for a in res.get("token_accounts") or []:
                amt=int(a.get("amount",0)); o=a.get("owner")
                if amt>0 and o: per[o]=per.get(o,0)+amt
            cur=res.get("cursor")
            if not cur: break
        total=sum(per.values()); top=sorted(per.items(),key=lambda kv:kv[1],reverse=True)[:20]
        owners=[o for o,_ in top]
        mr=(await hx.post(base,json={"jsonrpc":"2.0","id":1,"method":"getMultipleAccounts","params":[owners,{"encoding":"jsonParsed"}]})).json()
        prog={o:((v or {}).get("owner","")) for o,v in zip(owners,(mr.get("result") or {}).get("value") or [])}
    cls={}
    for o,a in top:
        if o==r["pair_address"] or o in KNOWN_AMM: cls[o]="VERIFIED_POOL_VAULT"
        elif prog.get(o) in KNOWN_PROG: cls[o]="VERIFIED_POOL_VAULT"
        elif prog.get(o)!=SYS: cls[o]="PROGRAM_OWNED_UNCLASSIFIED"
        else: cls[o]="REGULAR_WALLET"
    exc_ver=sum(a for o,a in per.items() if cls.get(o)=="VERIFIED_POOL_VAULT")
    exc_all=sum(a for o,a in per.items() if cls.get(o) in ("VERIFIED_POOL_VAULT","PROGRAM_OWNED_UNCLASSIFIED"))
    elig_ver=total-exc_ver
    top10_raw=sum(a for _,a in top[:10])
    top10_elig=sum(a for o,a in top if cls.get(o)!="VERIFIED_POOL_VAULT")[:10] if False else sum(sorted([a for o,a in per.items() if cls.get(o)!="VERIFIED_POOL_VAULT"],reverse=True)[:10])
    raw_conc=top10_raw/total*100
    adj_ver=top10_elig/elig_ver*100 if elig_ver else None
    print("=== 49ers NUMERIC AUDIT (raw amounts) ===")
    print(f"total_held={total}")
    print(f"excluded_verified={exc_ver}  excluded_allprog={exc_all}")
    print(f"eligible_verified={elig_ver}")
    print(f"top10_raw_amount={top10_raw}  top10_eligible_amount={top10_elig}")
    print(f"raw_concentration={raw_conc:.4f}%")
    print(f"adjusted(verified-only)={adj_ver:.4f}%")
    for o,a in top:
        if cls[o]!="REGULAR_WALLET":
            print(f"  {o} amount={a} pct={a/total*100:.3f} class={cls[o]} program={prog.get(o)}")
    await c.execute("""ALTER TABLE concentration_audits ADD COLUMN IF NOT EXISTS raw_amounts jsonb,
        ADD COLUMN IF NOT EXISTS adjusted_verified float8, ADD COLUMN IF NOT EXISTS adjusted_allprog float8""")
    await c.execute("""INSERT INTO concentration_audits(symbol,token_address,pair_address,top_holders,vault_evidence,conclusion,raw_amounts,adjusted_verified,adjusted_allprog)
        VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9)""","49ers",r["token_address"],r["pair_address"],
        json.dumps([{"owner":o,"amount":a,"class":cls[o],"program":prog.get(o)} for o,a in top]),
        json.dumps({o:cls[o] for o,_ in top if cls[o]!="REGULAR_WALLET"}),
        "numeric_audit_v2: PDA-only != vault; verified-only exclusion",
        json.dumps({"total":total,"exc_ver":exc_ver,"exc_all":exc_all,"elig_ver":elig_ver,
                    "top10_raw":top10_raw,"top10_elig":top10_elig}),
        adj_ver, (sum(sorted([a for o,a in per.items() if cls.get(o) not in ("VERIFIED_POOL_VAULT","PROGRAM_OWNED_UNCLASSIFIED")],reverse=True)[:10])/(total-exc_all)*100 if total-exc_all else None))
    await c.close(); print("NUMERIC AUDIT STORED (prior rows untouched)")
asyncio.run(main())