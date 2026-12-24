# sellability_prototype.py — research-only sell simulation (PumpSwap), multi-state, NO send
import asyncio, os, json, base64
from urllib.parse import urlparse, unquote
from datetime import datetime, timezone
import httpx, asyncpg
from dotenv import load_dotenv
load_dotenv()
from src.security.key_pool import HeliusKeyPool
SOL="So11111111111111111111111111111111111111112"
USER="9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVL9zYtAWWM"
TEST_VERSION="sell_v1_pumpswap"
async def main():
    u=os.getenv("DATABASE_URL","").replace("postgresql+asyncpg://","postgresql://"); p=urlparse(u)
    c=await asyncpg.connect(host=p.hostname,port=p.port or 5432,user=unquote(p.username or ""),
        password=unquote(p.password or ""),database=p.path.lstrip("/"),ssl="require",timeout=60)
    await c.execute("""CREATE TABLE IF NOT EXISTS sellability_test(
        test_id uuid PRIMARY KEY DEFAULT gen_random_uuid(), chain text, token_address text,
        pair_address text, dex text, tested_at timestamptz, input_amount text,
        simulation_status text, failure_category text, simulation_reference text, test_version text)""")
    pairs=await c.fetch("""SELECT t.token_address,p.pair_address,p.dex_id FROM pairs p
        JOIN tokens t ON p.token_id=t.token_id WHERE t.chain='solana' AND p.dex_id='pumpswap'
        ORDER BY p.first_seen_at DESC LIMIT 8""")
    rpc=f"https://mainnet.helius-rpc.com/?api-key={HeliusKeyPool().get_next_key()}"
    async with httpx.AsyncClient(timeout=30) as hx:
        for pr in pairs:
            status="UNKNOWN_FAILURE"; ref=""
            try:
                q=await hx.get("https://quote-api.jup.ag/v6/quote",params={
                    "inputMint":pr["token_address"],"outputMint":SOL,"amount":"1000000","slippageBps":"50"})
                qr=q.json()
                if not qr.get("routePlan"): status="ROUTE_UNAVAILABLE"
                else:
                    sw=(await hx.post("https://quote-api.jup.ag/v6/swap",json={
                        "quoteResponse":qr,"userPublicKey":USER,"wrapAndUnwrapSol":True})).json()
                    tx=sw.get("swapTransaction")
                    if not tx: status="ROUTE_UNAVAILABLE"
                    else:
                        sim=(await hx.post(rpc,json={"jsonrpc":"2.0","id":1,"method":"simulateTransaction",
                            "params":[tx,{"encoding":"base64","sigVerify":False,"replaceRecentBlockhash":True}]})).json()
                        val=(sim.get("result") or {}).get("value") or {}
                        err=val.get("err"); ref=json.dumps(val.get("logs",[])[-3:])
                        if err is None: status="SELL_SIMULATION_SUCCESS"
                        elif "AccountNotFound" in json.dumps(err): status="INVALID_ACCOUNT"
                        elif json.dumps(err).find('"Custom":1')>=0: status="INSUFFICIENT_BALANCE"
                        elif "Frozen" in json.dumps(err): status="SELL_SIMULATION_REVERT"
                        else: status="SELL_SIMULATION_REVERT"
            except Exception as e:
                status="RPC_ERROR"; ref=str(e)
            await c.execute("""INSERT INTO sellability_test
                (chain,token_address,pair_address,dex,tested_at,input_amount,simulation_status,failure_category,simulation_reference,test_version)
                VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)""",
                "solana",pr["token_address"],pr["pair_address"],pr["dex_id"],datetime.now(timezone.utc),
                "1000000",status,status,ref,TEST_VERSION)
            print(f"{pr['token_address'][:8]} {pr['dex_id']:9s} -> {status}")
    await c.close(); print("SELLABILITY PROTOTYPE DONE (research-only, no send)")
asyncio.run(main())