# restore_test_sqlite.py — independent logical restore into a SEPARATE SQLite file
import sqlite3, csv
from pathlib import Path

BACKUP = Path(r"E:\coin-one\data_backup\logical_2026-12-22_105219")
DB = Path(r"E:\coin-one\data_backup\restore_test.db")
if DB.exists(): DB.unlink()
con = sqlite3.connect(DB); cur = con.cursor()

seen = {}
for f in sorted(BACKUP.glob("*.csv")):
    base = f.name.split(".part")[0].replace(".csv", "")
    with open(f, newline="", encoding="utf-8") as fh:
        rd = csv.reader(fh); header = next(rd)
        if base not in seen:
            cols = ", ".join(f'"{h}" TEXT' for h in header)
            cur.execute(f'CREATE TABLE "{base}" ({cols})')
            seen[base] = header
        ph = ",".join("?" * len(header))
        batch = []
        for row in rd:
            batch.append(row)
            if len(batch) >= 5000:
                cur.executemany(f'INSERT INTO "{base}" VALUES ({ph})', batch); batch = []
        if batch: cur.executemany(f'INSERT INTO "{base}" VALUES ({ph})', batch)
con.commit()

print("=== RESTORED COUNTS ===")
for t in seen:
    print(f"{t:40s}", cur.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0])

print("=== RELATION / INTEGRITY CHECKS ===")
q = lambda s: cur.execute(s).fetchone()[0]
print("signals⋈outcomes :", q('SELECT COUNT(*) FROM signals s JOIN outcomes o ON s.decision_id=o.decision_id'))
print("signals⋈tokens   :", q('SELECT COUNT(*) FROM signals s JOIN tokens t ON s.token_id=t.token_id'))
print("ticks⋈tokens     :", q('SELECT COUNT(*) FROM price_ticks p JOIN tokens t ON p.token_id=t.token_id'))
print("orphan outcomes  :", q('SELECT COUNT(*) FROM outcomes o LEFT JOIN signals s ON o.decision_id=s.decision_id WHERE s.decision_id IS NULL'))
print("orphan ticks     :", q('SELECT COUNT(*) FROM price_ticks p LEFT JOIN tokens t ON p.token_id=t.token_id WHERE t.token_id IS NULL'))
print("dup tick groups  :", q('SELECT COUNT(*) FROM (SELECT token_id,pair_id,observed_at FROM price_ticks GROUP BY 1,2,3 HAVING COUNT(*)>1)'))
con.close()
print("RESTORE TEST DONE ->", DB)