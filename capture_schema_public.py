import os, subprocess, shutil, time
from urllib.parse import urlparse, unquote
from datetime import datetime, timezone
from dotenv import load_dotenv
ROOT=os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(ROOT,".env"))
u=os.getenv("DATABASE_URL","").replace("postgresql+asyncpg://","postgresql://")
p=urlparse(u)
cand=[shutil.which("pg_dump")]
for base in [r"C:\Program Files\PostgreSQL",r"C:\Program Files (x86)\PostgreSQL",
             r"E:\Program Files\PostgreSQL",r"C:\PostgreSQL",r"D:\PostgreSQL"]:
    if os.path.isdir(base):
        for v in sorted(os.listdir(base),reverse=True):
            cand.append(os.path.join(base,v,"bin","pg_dump.exe"))
PG=next((c for c in cand if c and os.path.isfile(c)),None)
print("pg_dump =",PG)
if not PG:
    print("NO pg_dump on this machine -> DDL capture must wait for company PC"); raise SystemExit
env=dict(os.environ)
env.update(PGHOST=p.hostname,PGPORT=str(p.port or 5432),
           PGUSER=unquote(p.username or ""),PGPASSWORD=unquote(p.password or ""),
           PGDATABASE=p.path.lstrip("/"),PGSSLMODE="require",PGCONNECT_TIMEOUT="20")
env["PGOPTIONS"]="-c statement_timeout=0 -c idle_in_transaction_session_timeout=0"
stamp=datetime.now(timezone.utc).strftime("%Y-%m-%d_%H%M%S")
out=os.path.join(ROOT,"data_backup","schema_public_"+stamp); os.makedirs(out,exist_ok=True)
fp=os.path.join(out,"schema_public.sql")
flags=["--schema-only","--schema=public","--no-tablespaces","--no-owner","--no-privileges","-f",fp]
for attempt in range(1,4):
    r=subprocess.run([PG]+flags,env=env,capture_output=True,text=True)
    if r.returncode==0: break
    print("attempt "+str(attempt)+" failed: "+(r.stderr or "")[:220]); time.sleep(4*attempt)
if r.returncode!=0:
    print("ALL ATTEMPTS FAILED"); raise SystemExit
txt=open(fp,encoding="utf-8",errors="ignore").read()
print("bytes        =",os.path.getsize(fp))
for lab in ["CREATE TABLE","ALTER TABLE","CREATE INDEX","CREATE SEQUENCE","CREATE VIEW","GRANT","OWNER TO","CREATE POLICY"]:
    print(lab.ljust(16)+"=",txt.count(lab))
print("EXPECTED CREATE TABLE = 28")
print("OUT =",out)
print("READ-ONLY. No database modified.")
