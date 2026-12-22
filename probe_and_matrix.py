# probe_and_matrix.py — P0-08 independent re-probe + P0-10 capability matrix + counterfactual
import asyncio, os, json, sys
from pathlib import Path
from urllib.parse import urlparse, unquote
from datetime import datetime, timezone
import asyncpg
from dotenv import load_dotenv
sys.path.insert(0, str(Path(__file__).parent))
load_dotenv()
from src.security.helius import HeliusProvider

MINTS = ["PNUT", "ON1", "49ers"]

async def main():
    u = os.getenv("DATABASE_URL", "").replace("postgresql+asyncpg://", "postgresql://")
    p = urlparse(u)
    c = await asyncpg.connect(host=p.hostname, port=p.port or 5432, user=unquote(p.username or ""),
                              password=unquote(p.password or ""), database=p.path.lstrip("/"),
                              ssl="require", timeout=60)
    await c.execute("""CREATE TABLE IF NOT EXISTS concentration_probes(
        probe_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        probe_at timestamptz NOT NULL DEFAULT now(),
        symbol text, token_address text, pair_address text,
        algo_version text, status text, is_complete boolean,
        total_held numeric, owner_count int, eligible_owner_count int,
        raw_top10_pct float8, adjusted_top10_pct float8, excluded_supply_pct float8,
        excluded_accounts jsonb, evidence text)""")
    await c.execute("""CREATE TABLE IF NOT EXISTS capability_matrix_snapshot(
        snap_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        snap_at timestamptz NOT NULL DEFAULT now(),
        chain_id text, capability text, assessed int, unknown int, provider text)""")

    rows = await c.fetch("""SELECT DISTINCT ON (symbol) symbol, token_address, pair_address
        FROM signals WHERE chain_id='solana' AND symbol = ANY($1::text[])
        ORDER BY symbol, decision_at DESC""", MINTS)
    prov = HeliusProvider()
    print("=== RE-PROBE (current algorithm, NOT historical evidence) ===")
    for r in rows:
        f = await prov.get_holder_concentration(r["token_address"], r["pair_address"])
        v = f.value or {}
        await c.execute("""INSERT INTO concentration_probes
            (symbol,token_address,pair_address,algo_version,status,is_complete,total_held,
             owner_count,eligible_owner_count,raw_top10_pct,adjusted_top10_pct,
             excluded_supply_pct,excluded_accounts,evidence)
            VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14)""",
            r["symbol"], r["token_address"], r["pair_address"], v.get("algo_version"),
            f.status.value, bool(v.get("is_complete")), v.get("total_held"),
            v.get("owner_count"), v.get("eligible_owner_count"), v.get("raw_top10_pct"),
            v.get("adjusted_top10_pct"), v.get("excluded_supply_pct"),
            json.dumps(v.get("excluded_accounts", [])), "current_reprobe")
        print(f"{r['symbol']:8s} raw={v.get('raw_top10_pct')} adj={v.get('adjusted_top10_pct')} "
              f"excl={v.get('excluded_supply_pct')} n_excl={len(v.get('excluded_accounts', []))}")
        for e in v.get("excluded_accounts", []):
            print(f"    {e['owner']}  {e['pct_of_held']:.2f}%  {e['reason']}")
    await prov.client.aclose()

    print("\n=== CAPABILITY MATRIX (assessed vs unknown, per chain) ===")
    caps = {"honeypot": "is_honeypot", "buy_tax": "buy_tax", "sell_tax": "sell_tax",
            "concentration": "top10_holders_pct", "holder_count": "holder_count"}
    for ch in ["solana", "bsc", "ethereum", "base"]:
        for name, col in caps.items():
            a = await c.fetchval(f"SELECT COUNT({col}) FROM signals WHERE chain_id=$1 AND evaluation_stage='T0'", ch)
            t = await c.fetchval("SELECT COUNT(*) FROM signals WHERE chain_id=$1 AND evaluation_stage='T0'", ch)
            src = await c.fetchval("SELECT mode() WITHIN GROUP (ORDER BY holder_data_source) FROM signals WHERE chain_id=$1", ch)
            await c.execute("INSERT INTO capability_matrix_snapshot(chain_id,capability,assessed,unknown,provider) VALUES($1,$2,$3,$4,$5)",
                            ch, name, a, t - a, src or "")
            print(f"{ch:9s} {name:14s} assessed={a:5d} unknown={t-a:5d} provider={src}")

    print("\n=== COUNTERFACTUAL (solana, no decision changes) ===")
    cf = await c.fetchrow("""SELECT
        COUNT(*) FILTER (WHERE status='UNVERIFIED') AS unver,
        COUNT(*) FILTER (WHERE status='UNVERIFIED'
            AND COALESCE(jsonb_array_length(reject_reasons::jsonb),0)=0
            AND holder_count>=3 AND top10_holders_pct IS NOT NULL) AS blocked_only_by_tax_honeypot,
        COUNT(*) FILTER (WHERE status='APPROVED') AS appr
        FROM signals WHERE chain_id='solana' AND evaluation_stage='T0'""")
    print(dict(cf))
    await c.close()
    print("\nDONE — snapshots stored in concentration_probes / capability_matrix_snapshot")

asyncio.run(main())