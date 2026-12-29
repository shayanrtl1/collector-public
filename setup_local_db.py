# setup_local_db.py -- verify auth, list databases, create coin_one if absent.
# ONLY write: CREATE DATABASE coin_one. Never touches any other database.
import asyncio, os
from urllib.parse import urlparse, unquote
import asyncpg
from dotenv import load_dotenv
load_dotenv()

async def main():
    u = os.getenv("LOCAL_DATABASE_URL","")
    if not u:
        print("LOCAL_DATABASE_URL missing in .env"); return
    p = urlparse(u.replace("postgresql+asyncpg://","postgresql://"))
    kw = dict(host=p.hostname, port=p.port or 5432,
              user=unquote(p.username or ""), password=unquote(p.password or ""),
              timeout=15)
    try:
        c = await asyncpg.connect(database="postgres", **kw)
    except Exception as e:
        name = type(e).__name__; msg = str(e)[:200]
        low = msg.lower()
        if "password" in low or "authentication" in low:
            print("AUTH FAILED -> password in .env is WRONG:", name, msg)
        elif isinstance(e, OSError):
            print("SERVER NOT RUNNING ->", name, msg)
        else:
            print("CONNECT FAILED ->", name, msg)
        return
    print("AUTH OK  (password verified against the server)")
    print("version =", (await c.fetchval("SELECT version()"))[:70])
    print("--- databases on this server (READ-ONLY) ---")
    rows = await c.fetch("SELECT datname, pg_size_pretty(pg_database_size(datname)) sz "
                         "FROM pg_database WHERE datistemplate=false ORDER BY datname")
    for r in rows: print("   ", r["datname"], "|", r["sz"])
    names = [r["datname"] for r in rows]
    if "coin_one" in names:
        print("coin_one already exists -> not creating")
    else:
        await c.execute("CREATE DATABASE coin_one OWNER postgres ENCODING 'UTF8'")
        print("CREATED coin_one")
    await c.close()
    c2 = await asyncpg.connect(database="coin_one", **kw)
    r = await c2.fetchrow("SELECT current_database() db, current_user usr")
    print("connected to:", r["db"], "| as:", r["usr"])
    n = await c2.fetchval("SELECT COUNT(*) FROM information_schema.tables "
                          "WHERE table_schema='public' AND table_type='BASE TABLE'")
    print("public base tables =", n, "(expected 0)")
    await c2.close()
    print("LOCAL DESTINATION READY - no other database touched")

asyncio.run(main())
