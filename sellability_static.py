# sellability_static.py — static sell-restriction probe (no balance needed), research-only
import asyncio, os, json
from urllib.parse import urlparse, unquote
from datetime import datetime, timezone
import httpx, asyncpg
from dotenv import load_dotenv
load_dotenv()
from src.security.key_pool import HeliusKeyPool
async def main():
    u=os.getenv("DATABASE_URL","").replace("postgresql+asyncpg://","postgresql://"); p=urlparse(u)
    c=await asyncpg.connect(host=p.hostname,port=p.port or 5432,user=unquote(p.username or ""),
        password=unquote(p.password or ""),database=p.path.lstrip("/"),ssl="require",timeout=60)
    await c.execute("""CREATE TABLE IF NOT EXISTS sellability_static(
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(), token_address text, tested_at timestamptz,
        token_program text, freeze_authority text, mint_authority text, extensions jsonb,
        static_status text)""")
    mints=await c.fetch("""SELECT t.token_address FROM pairs p JOIN tokens t ON p.token_id=t.token_id
        WHERE t.chain='solana' AND p.dex_id='pumpswap' ORDER BY p.first_seen_at DESC LIMIT 12""")
    rpc=f"https://mainnet.helius-rpc.com/?api-key={HeliusKeyPool().get_next_key()}"
    async with httpx.AsyncClient(timeout=30) as hx:
        for m in mints:
            r=(await hx.post(rpc,json={"jsonrpc":"2.0","id":1,"method":"getAccountInfo",
                "params":[m["token_address"],{"encoding":"jsonParsed"}]})).json()
            v=((r.get("result") or {}).get("value")) or {}
            data=v.get("data") or {}; info=data.get("parsed",{}).get("info",{})
            prog=v.get("owner","")
            ext={e.get("extension"):e.get("state") for e in info.get("extensions",[])} if isinstance(info.get("extensions"),list) else {}
            fa=info.get("freezeAuthority"); ma=info.get("mintAuthority")
            if "nonTransferable" in ext: st="NOT_TRANSFERABLE"
            elif (ext.get("defaultAccountState") or {}).get("state")=="frozen": st="FROZEN_BY_DEFAULT"
            elif "transferHook" in ext: st="TRANSFER_HOOK_PRESENT"
            elif "permanentDelegate" in ext: st="PERMANENT_DELEGATE"
            elif fa: st="FREEZE_AUTHORITY_PRESENT"
            else: st="NO_STATIC_RESTRICTION"
            await c.execute("""INSERT INTO sellability_static
                (token_address,tested_at,token_program,freeze_authority,mint_authority,extensions,static_status)
                VALUES($1,$2,$3,$4,$5,$6,$7)""",
                m["token_address"],datetime.now(timezone.utc),prog,fa,ma,json.dumps(ext),st)
            print(f"{m['token_address'][:8]} prog={prog[:6]} freeze={bool(fa)} -> {st}")
    await c.close(); print("STATIC PROBE DONE (research-only)")
asyncio.run(main())