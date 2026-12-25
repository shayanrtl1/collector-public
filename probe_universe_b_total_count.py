# probe_universe_b_total_count.py -- READ-ONLY. NO DB WRITES. Resumable census.
import asyncio, os, json, time
import httpx
from dotenv import load_dotenv
load_dotenv()
from src.security.key_pool import HeliusKeyPool

PUMP="pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA"
POOL_LEN=301; DISC_B58="hQrXeCntzbV"
STATE=os.path.join("data_backup","ub_census_state.json")
MAX_PAGES=3000; TIME_BUDGET=900.0; SAVE_EVERY=50
kp=HeliusKeyPool()

async def rpc(hx,method,params):
    url="https://mainnet.helius-rpc.com/?api-key="+kp.get_next_key()
    r=await hx.post(url,json={"jsonrpc":"2.0","id":1,"method":method,"params":params},timeout=120.0)
    j=r.json()
    if "error" in j: raise RuntimeError(str(j["error"])[:200])
    return j.get("result")

async def main():
    os.makedirs("data_backup",exist_ok=True)
    st={"key":None,"count":0,"pages":0}
    if os.path.exists(STATE):
        st=json.load(open(STATE,encoding="utf-8"))
        print("resume: pages="+str(st["pages"])+" count="+str(st["count"]))
    t0=time.time(); stop="max_pages"
    async with httpx.AsyncClient(timeout=120.0) as hx:
        while st["pages"]<MAX_PAGES:
            if time.time()-t0>TIME_BUDGET: stop="time_budget"; break
            cfg={"encoding":"base64",
                 "filters":[{"dataSize":POOL_LEN},{"memcmp":{"offset":0,"bytes":DISC_B58}}],
                 "dataSlice":{"offset":0,"length":0},"limit":1000,"withContext":True}
            if st["key"]: cfg["paginationKey"]=st["key"]
            try:
                res=await rpc(hx,"getProgramAccountsV2",[PUMP,cfg])
            except Exception as e:
                print("[!!] page "+str(st["pages"]+1)+": "+str(e)[:200]); stop="error"; break
            val=res.get("value") if isinstance(res,dict) and "value" in res else res
            val=val or {}
            accs=val.get("accounts") or []
            st["key"]=val.get("paginationKey")
            st["count"]+=len(accs); st["pages"]+=1
            if st["pages"]%SAVE_EVERY==0:
                json.dump(st,open(STATE,"w",encoding="utf-8"))
                print("  page "+str(st["pages"])+"  count="+str(st["count"])+
                      "  elapsed="+format(time.time()-t0,".1f")+"s")
            if not st["key"]: stop="complete"; break
    json.dump(st,open(STATE,"w",encoding="utf-8"))
    dt=time.time()-t0
    print()
    print("=== CENSUS (count-only, no writes) ===")
    print("  pages="+str(st["pages"])+"  pool_count="+str(st["count"])+
          "  elapsed="+format(dt,".1f")+"s  stop="+stop)
    if st["pages"]:
        rate=st["count"]/dt if dt>0 else 0
        print("  pools/page="+format(st["count"]/st["pages"],".0f")+
              "  pools/sec="+format(rate,".0f"))
    print("  complete="+str(stop=="complete"))
    print("  state_saved="+STATE)

asyncio.run(main())