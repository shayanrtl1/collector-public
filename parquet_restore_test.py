import json, hashlib
from pathlib import Path
import pandas as pd
OUT = Path(r"C:\Users\USER\Coin one\data_backup\archive_parquet")
man = json.loads((OUT/"manifest.json").read_text())
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
allok = True
frames = {}
for t in man["tables"]:
    rows = 0; ok = True
    for f in t["files"]:
        p = OUT/f["path"]
        if sha(p) != f["sha256"]: ok = False
        df = pd.read_parquet(p); rows += len(df); frames[t["table"]] = df
    match = (rows == t["rows"]) and ok
    allok &= match
    t["restore_test"] = "passed" if match else "failed"
    print(f"{t['table']:28s} rows={rows:7d} sha_ok={ok} count_ok={rows==t['rows']}")
s, o, tk = frames["signals"], frames["outcomes"], frames["tokens"]
print("signals⋈outcomes:", len(s.merge(o, on="decision_id")))
print("orphan outcomes :", len(o.merge(s, on="decision_id", how="left").query("decision_id not in @s.decision_id")))
(OUT/"manifest.json").write_text(json.dumps(man, indent=2))
print("PARQUET RESTORE:", "PASS" if allok else "FAIL")