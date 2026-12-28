# emergency_backup3.py
# Logical data export: chunked + resumable + streaming zip (low RAM, no freeze).
# READ-ONLY against the database. Writes only under data_backup/.
import asyncio, os, sys, json, time, hashlib, zipfile, shutil
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse, unquote
import asyncpg
from dotenv import load_dotenv

ROOT = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(ROOT, ".env"))

URL = os.getenv("DATABASE_URL", "").replace("postgresql+asyncpg://", "postgresql://")
P = urlparse(URL)
TS_PREF = ["observed_at", "decision_at", "started_at", "calculated_at",
           "created_at", "first_seen_at"]
CHUNK_DAYS = 7
CHUNK_THRESHOLD = 20000
IO_BLOCK = 1024 * 1024


def log(m):
    print(m, flush=True)


def mb(n):
    return round(n / 1048576.0, 2)


def eta(sec):
    if sec is None or sec < 0:
        return "?"
    m, s = divmod(int(sec), 60)
    return str(m) + "m" + str(s).zfill(2) + "s"


async def connect():
    return await asyncpg.connect(
        host=P.hostname, port=P.port or 5432,
        user=unquote(P.username or ""), password=unquote(P.password or ""),
        database=P.path.lstrip("/"), ssl="require", timeout=60,
        command_timeout=900,
    )


async def copy_chunk(query, path, tries=3):
    tmp = path + ".part"
    for i in range(tries):
        c = None
        try:
            c = await connect()
            await c.copy_from_query(query, output=tmp, format="binary")
            if os.path.exists(path):
                os.remove(path)
            os.replace(tmp, path)
            return True, os.path.getsize(path)
        except Exception as e:
            log("      retry " + str(i + 1) + "/" + str(tries) + ": " + type(e).__name__)
            if os.path.exists(tmp):
                try: os.remove(tmp)
                except Exception: pass
            await asyncio.sleep(3 * (i + 1))
        finally:
            if c:
                try: await c.close()
                except Exception: pass
    return False, 0


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(IO_BLOCK)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def zip_stream(folder, zip_path):
    names = sorted(os.listdir(folder))
    total = sum(os.path.getsize(os.path.join(folder, n)) for n in names)
    done = 0
    t0 = time.time()
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED,
                         compresslevel=6, allowZip64=True) as z:
        for n in names:
            p = os.path.join(folder, n)
            sz = os.path.getsize(p)
            with open(p, "rb") as src, z.open(n, "w", force_zip64=True) as dst:
                while True:
                    b = src.read(IO_BLOCK)
                    if not b:
                        break
                    dst.write(b)
            done += sz
            pct = 100.0 * done / total if total else 100.0
            log("  zip " + format(pct, "5.1f") + "%  " + n + "  (" + str(mb(sz)) + " MB)")
    return total, time.time() - t0


async def main():
    if not P.hostname:
        log("ERROR: DATABASE_URL not found in .env")
        return

    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d_%H%M%S")
    base = os.path.join(ROOT, "data_backup")
    out = os.path.join(base, "logical_" + stamp)
    os.makedirs(out, exist_ok=True)

    log("=== coin_one logical backup v3 ===")
    log("host: " + str(P.hostname))
    log("out : " + out)
    log("")

    c = await connect()
    tabs = [r["tablename"] for r in await c.fetch(
        "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename")]

    plan = []
    log("--- planning ---")
    for t in tabs:
        n = await c.fetchval('SELECT COUNT(*) FROM "' + t + '"')
        cols = await c.fetch("""
            SELECT column_name, data_type, is_nullable, column_default
            FROM information_schema.columns
            WHERE table_schema='public' AND table_name=$1 ORDER BY ordinal_position
        """, t)
        names = [r["column_name"] for r in cols]
        ts = next((x for x in TS_PREF if x in names), None)
        lo = hi = None
        nchunks = 1
        if n > CHUNK_THRESHOLD and ts:
            r = await c.fetchrow('SELECT MIN("' + ts + '") a, MAX("' + ts + '") b FROM "' + t + '"')
            lo, hi = r["a"], r["b"]
            if lo is not None and hi is not None:
                span = (hi - lo).total_seconds() / 86400.0
                nchunks = max(1, int(span / CHUNK_DAYS) + 1)
        plan.append({"table": t, "rows": n, "cols": [dict(x) for x in cols],
                     "ts": ts, "lo": lo, "hi": hi, "nchunks": nchunks})
        log("  " + t.ljust(38) + str(n).rjust(9) + " rows  chunks=" + str(nchunks))

    total_rows = sum(p["rows"] for p in plan)
    total_chunks = sum(p["nchunks"] for p in plan)
    log("")
    log("TOTAL: " + str(total_rows) + " rows in " + str(len(plan)) +
        " tables, " + str(total_chunks) + " chunks")
    log("")

    manifest = {"created_at_utc": stamp, "tool": "emergency_backup3.py",
                "format": "postgresql_binary_copy",
                "snapshot_note": ("NOT a single consistent snapshot: each chunk uses its own "
                                  "connection while the database stays live. Per-table counts "
                                  "and export window are recorded below."),
                "not_included": ["roles", "grants", "extensions", "tablespaces"],
                "total_rows_planned": total_rows, "tables": {}}

    order = sorted(plan, key=lambda p: p["rows"])
    done_chunks = 0
    t_start = time.time()
    failed = []

    for p in order:
        t = p["table"]
        n = p["rows"]
        ts = p["ts"]
        parts = []
        bytes_sum = 0
        t_tab = time.time()

        if n == 0:
            fp = os.path.join(out, t + ".bin")
            ok, sz = await copy_chunk('SELECT * FROM "' + t + '"', fp)
            if ok:
                parts.append(t + ".bin"); bytes_sum += sz
            else:
                failed.append(t + ".bin")
            done_chunks += 1

        elif p["nchunks"] > 1 and p["lo"] is not None:
            a = p["lo"]
            hi = p["hi"]
            k = 0
            while a <= hi:
                b = a + timedelta(days=CHUNK_DAYS)
                fn = t + ".part" + str(k).zfill(3) + ".bin"
                fp = os.path.join(out, fn)
                if os.path.exists(fp) and os.path.getsize(fp) > 0:
                    sz = os.path.getsize(fp)
                    log("  " + t + " chunk " + str(k).zfill(3) + " skip (exists)")
                else:
                    q = ('SELECT * FROM "' + t + '" WHERE "' + ts + '" >= ' +
                         "'" + a.isoformat() + "' AND \"" + ts + "\" < '" + b.isoformat() + "'")
                    ok, sz = await copy_chunk(q, fp)
                    if not ok:
                        failed.append(fn)
                        log("  FAILED " + fn)
                if os.path.exists(fp):
                    parts.append(fn); bytes_sum += sz
                done_chunks += 1
                el = time.time() - t_start
                rate = done_chunks / el if el > 0 else 0
                rem = (total_chunks - done_chunks) / rate if rate > 0 else None
                log("  " + t + " chunk " + str(k).zfill(3) + "  " + str(mb(sz)) +
                    " MB   [" + str(done_chunks) + "/" + str(total_chunks) +
                    "]  elapsed " + eta(el) + "  eta " + eta(rem))
                a = b
                k += 1
        else:
            fn = t + ".bin"
            fp = os.path.join(out, fn)
            ok, sz = await copy_chunk('SELECT * FROM "' + t + '"', fp)
            if ok:
                parts.append(fn); bytes_sum += sz
            else:
                failed.append(fn)
            done_chunks += 1

        cons = await c.fetch("""
            SELECT conname, pg_get_constraintdef(oid) AS def
            FROM pg_constraint WHERE conrelid = to_regclass('public.'||$1)
        """, t)
        idx = await c.fetch(
            "SELECT indexname, indexdef FROM pg_indexes "
            "WHERE schemaname='public' AND tablename=$1", t)
        n_end = await c.fetchval('SELECT COUNT(*) FROM "' + t + '"')

        manifest["tables"][t] = {
            "rows_at_plan": n, "rows_at_end": n_end, "live_drift": n_end - n,
            "ts_column": ts,
            "export_window": {"from": str(p["lo"]), "to": str(p["hi"])},
            "parts": parts, "bytes": bytes_sum,
            "columns": p["cols"],
            "constraints": [dict(x) for x in cons],
            "indexes": [dict(x) for x in idx],
            "export_seconds": round(time.time() - t_tab, 1),
        }
        log("OK " + t.ljust(38) + str(n).rjust(9) + " rows  parts=" + str(len(parts)) +
            "  " + str(mb(bytes_sum)) + " MB  drift=" + str(n_end - n))

    # schema objects beyond tables (architect's caveat)
    manifest["views"] = [dict(r) for r in await c.fetch(
        "SELECT viewname, definition FROM pg_views WHERE schemaname='public'")]
    manifest["functions"] = [dict(r) for r in await c.fetch("""
        SELECT p.proname, pg_get_function_identity_arguments(p.oid) AS args,
               pg_get_functiondef(p.oid) AS def
        FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
        WHERE n.nspname='public'""")]
    manifest["triggers"] = [dict(r) for r in await c.fetch("""
        SELECT tgname, relname AS table_name, pg_get_triggerdef(t.oid) AS def
        FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid
        JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname='public' AND NOT t.tgisinternal""")]
    manifest["rls_policies"] = [dict(r) for r in await c.fetch(
        "SELECT schemaname, tablename, policyname, cmd, qual, with_check "
        "FROM pg_policies WHERE schemaname='public'")]
    manifest["sequences"] = [dict(r) for r in await c.fetch(
        "SELECT sequencename, last_value FROM pg_sequences WHERE schemaname='public'")]
    manifest["failed_parts"] = failed
    manifest["complete"] = (len(failed) == 0)
    await c.close()

    with open(os.path.join(out, "_manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False, default=str)

    log("")
    log("--- hashing (integrity) ---")
    hashes = {}
    for n in sorted(os.listdir(out)):
        if n.endswith(".bin"):
            hashes[n] = sha256_of(os.path.join(out, n))
    with open(os.path.join(out, "_sha256.json"), "w", encoding="utf-8") as f:
        json.dump(hashes, f, indent=2)
    log("  hashed " + str(len(hashes)) + " files")

    log("")
    log("--- streaming zip (low RAM) ---")
    zip_path = out + ".zip"
    raw_total, zsec = zip_stream(out, zip_path)
    zsize = os.path.getsize(zip_path)

    log("")
    log("=== BACKUP DONE ===")
    log("  rows planned : " + str(total_rows))
    log("  raw exported : " + str(mb(raw_total)) + " MB")
    log("  zip          : " + zip_path)
    log("  zip size     : " + str(mb(zsize)) + " MB  (" +
        format(100.0 * zsize / raw_total if raw_total else 0, ".1f") + "% of raw)")
    log("  zip seconds  : " + format(zsec, ".1f"))
    log("  total elapsed: " + eta(time.time() - t_start))
    log("  COMPLETE     : " + str(len(failed) == 0))
    if failed:
        log("  FAILED PARTS : " + str(failed))
        log("  -> re-run the script; finished chunks are skipped.")
    log("")
    log("  free disk GB : " + str(round(shutil.disk_usage(base).free / 1073741824.0, 2)))


asyncio.run(main())