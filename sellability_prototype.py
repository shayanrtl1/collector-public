# sellability_prototype.py — research-only, multi-state, NO send; v3 fixes 429 + unfunded-revert labeling
import asyncio, os, json
from urllib.parse import urlparse, unquote
from datetime import datetime, timezone
import httpx, asyncpg
from dotenv import load_dotenv
load_dotenv()
from src.security.key_pool import HeliusKeyPool
SOL="So11111111111111111111111111111111111111112"
USER="9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVL9zYtAWWM"
JUP="https://lite-api.jup.ag/swap/v1"
TV="sell_v3_pumpswap"
async def main():
    u=os.getenv("DATABASE_URL","").replace("postgresql+asyncpg://","postgresql://"); p=urlparse(u)
    c=await asyncpg.connect(host=p.hostname,port=p.port or 5432,user=unquote(p.username or ""),
        password=unquote(p.password or ""),database=p.path.lstrip("/"),ssl="require",timeout=60)
    pairs=await c.fetch("""SELECT t.token_address,p.pair_address,p.dex_id FROM pairs p
        JOIN tokens t ON p.token_id=t.token_id WHERE t.chain='solana' AND p.dex_id='pumpswap'
        ORDER BY p.first_seen_at DESC LIMIT 8""")
    rpc=f"https://mainnet.helius-rpc.com/?api-key={HeliusKeyPool().get_next_key()}"
    async with httpx.AsyncClient(timeout=30) as hx:
        for pr in pairs:
            status="UNKNOWN_FAILURE"; ref=""
            try:
                qr=None
                for attempt in range(3):
                    q=await hx.get(f"{JUP}/quote",params={"inputMint":pr["token_address"],
                        "outputMint":SOL,"amount":"1000000","slippageBps":"50"})
                    if q.status_code==429:
                        await asyncio.sleep(2*(attempt+1)); continue
                    qr=q.json(); break
                if qr is None: status="RATE_LIMITED"; ref="429 after retries"
                elif not qr.get("routePlan"): status="ROUTE_UNAVAILABLE"; ref=json.dumps(qr)[:300]
                else:
                    sw=(await hx.post(f"{JUP}/swap",json={"quoteResponse":qr,
                        "userPublicKey":USER,"wrapAndUnwrapSol":True})).json()
                    tx=sw.get("swapTransaction")
                    if not tx: status="ROUTE_UNAVAILABLE"; ref=json.dumps(sw)[:300]
                    else:
                        sim=(await hx.post(rpc,json={"jsonrpc":"2.0","id":1,"method":"simulateTransaction",
                            "params":[tx,{"encoding":"base64","sigVerify":False,"replaceRecentBlockhash":True}]})).json()
                        val=(sim.get("result") or {}).get("value") or {}
                        err=val.get("err"); logs=val.get("logs") or []
                        ref=json.dumps({"err":err,"logs":logs[-6:]})[:600]
                        ej=json.dumps(err); lj=" ".join(logs).lower()
                        if err is None: status="SELL_SIMULATION_SUCCESS"
                        elif "insufficient" in lj or '"Custom":1' in ej: status="INSUFFICIENT_BALANCE"
                        elif "slippage" in lj or '"Custom":6000' in ej: status="SLIPPAGE_TECHNICAL"
                        elif "AccountNotFound" in ej: status="INVALID_ACCOUNT"
                        else: status="SELL_SIMULATION_REVERT"
            except Exception as e:
                status="RPC_ERROR"; ref=str(e)
            await c.execute("""INSERT INTO sellability_test
                (chain,token_address,pair_address,dex,tested_at,input_amount,simulation_status,failure_category,simulation_reference,test_version)
                VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)""",
                "solana",pr["token_address"],pr["pair_address"],pr["dex_id"],datetime.now(timezone.utc),
                "1000000",status,status,ref,TV)
            print(f"{pr['token_address'][:8]} -> {status}")
            await asyncio.sleep(1.5)
    await c.close(); print("SELLABILITY v3 DONE (research-only, no send)")
asyncio.run(main())