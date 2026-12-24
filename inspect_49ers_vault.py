import asyncio, os, httpx
from dotenv import load_dotenv
load_dotenv()
from src.security.key_pool import HeliusKeyPool
ADDRS=["WLHv2UAZm6z4KyaaELi5pjdbJh6RESMva1Rnn8pJVVh",
       "FoedsFfDt24DcFTPUxjgq3X9MepABq2QGyb7saAEsF3m",
       "4kqZ8Xg7fGJisGffzVQeD92WhVRDTeB1J2F2chSvFEzf"]
async def main():
    base=f"https://mainnet.helius-rpc.com/?api-key={HeliusKeyPool().get_next_key()}"
    async with httpx.AsyncClient(timeout=30) as hx:
        for a in ADDRS:
            r=(await hx.post(base,json={"jsonrpc":"2.0","id":1,"method":"getAccountInfo",
                "params":[a,{"encoding":"jsonParsed"}]})).json().get("result") or {}
            v=r.get("value")
            if not v: print(a[:8],"-> NOT_AN_ACCOUNT"); continue
            print(a[:8],"owner=",v.get("owner"),"executable=",v.get("executable"),
                  "lamports=",v.get("lamports"),"parsed=", (v.get("data") or {}).get("program"))
asyncio.run(main())
