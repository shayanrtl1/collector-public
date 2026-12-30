# capture_schema.py -- READ-ONLY on Supabase. Writes local .sql files only.
import os, subprocess
from urllib.parse import urlparse, unquote
from datetime import datetime, timezone
from dotenv import load_dotenv
ROOT = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(ROOT, ".env"))
PGDUMP = r"E:\Program Files\PostgreSQL\17\bin\pg_dump.exe"

u = os.getenv("DATABASE_URL","").replace("postgresql+asyncpg://","postgresql://")
p = urlparse(u)
env = dict(os.environ)
env["PGHOST"] = p.hostname
env["PGPORT"] = str(p.port or 5432)
env["PGUSER"] = unquote(p.username or "")
env["PGPASSWORD"] = unquote(p.password or "")
env["PGDATABASE"] = p.path.lstrip("/")
env["PGSSLMODE"] = "require"
env["PGCONNECT_TIMEOUT"] = "20"
print("host =", p.hostname, "| db =", env["PGDATABASE"], "| user =", env["PGUSER"])

stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d_%H%M%S")
out = os.path.join(ROOT, "data_backup", "schema_" + stamp)
os.makedirs(out, exist_ok=True)

jobs = [
    ("schema_full.sql",    ["--schema-only","--no-tablespaces"]),
    ("schema_restore.sql", ["--schema-only","--no-tablespaces","--no-owner","--no-privileges"]),
]
for name, flags in jobs:
    fp = os.path.join(out, name)
    cmd = [PGDUMP] + flags + ["-f", fp]
    r = subprocess.run(cmd, env=env, capture_output=True, text=True)
    if r.returncode != 0:
        print("FAILED " + name + " -> " + (r.stderr or "")[:400]); continue
    txt = open(fp, encoding="utf-8", errors="ignore").read()
    print("")
    print("=== " + name + " ===")
    print("  bytes         : " + str(os.path.getsize(fp)))
    for label, needle in [("CREATE TABLE","CREATE TABLE"),("ALTER TABLE","ALTER TABLE"),
                          ("CREATE INDEX","CREATE INDEX"),("CREATE POLICY","CREATE POLICY"),
                          ("GRANT","GRANT "),("CREATE SEQUENCE","CREATE SEQUENCE"),
                          ("CREATE VIEW","CREATE VIEW"),("CREATE FUNCTION","CREATE FUNCTION"),
                          ("CREATE EXTENSION","CREATE EXTENSION"),("OWNER TO","OWNER TO")]:
        print("  " + label.ljust(16) + ": " + str(txt.count(needle)))
    print("  server version line: " + next((l for l in txt.splitlines() if "Server version" in l), "-"))
print("")
print("OUT = " + out)
print("READ-ONLY capture done. No database was modified.")
