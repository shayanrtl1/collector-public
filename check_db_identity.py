import asyncio, os
from urllib.parse import urlparse, unquote
import asyncpg
from dotenv import load_dotenv
load_dotenv()

async def main():
    u = os.getenv("DATABASE_URL","").replace("postgresql+asyncpg://","postgresql://")
    p = urlparse(u); user = unquote(p.username or "")
    ref = user.split(".",1)[1] if "." in user else "(none)"
    print("host        =", p.hostname)
    print("port        =", p.port)
    print("database    =", p.path.lstrip("/"))
    print("PROJECT_REF =", ref)
    c = await asyncpg.connect(host=p.hostname, port=p.port or 5432, user=user,
        password=unquote(p.password or ""), database=p.path.lstrip("/"),
        ssl="require", timeout=60)
    r = await c.fetchrow("SELECT current_database() db, current_user usr, current_setting('search_path') sp")
    print("current_database =", r["db"], "| user =", r["usr"], "| search_path =", r["sp"])
    print("db_size =", await c.fetchval("SELECT pg_size_pretty(pg_database_size(current_database()))"))
    rows = await c.fetch("""SELECT table_schema, table_name FROM information_schema.tables
        WHERE table_name IN ('price_ticks','signals','tokens','job_runs','universe_b_pools')
        ORDER BY 1,2""")
    print("--- our tables ---")
    for x in rows: print("  ", x["table_schema"], ".", x["table_name"])
    if not rows: print("   NONE FOUND")
    print("public base tables =", await c.fetchval(
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'"))
    try:
        print("price_ticks rows =", await c.fetchval("SELECT COUNT(*) FROM public.price_ticks"))
        print("last tick        =", await c.fetchval("SELECT MAX(observed_at) FROM public.price_ticks"))
    except Exception as e:
        print("price_ticks ERROR:", type(e).__name__, str(e)[:150])
    await c.close()

asyncio.run(main())
