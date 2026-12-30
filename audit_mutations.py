import re, os
ROOT = os.path.dirname(os.path.abspath(__file__))
EXT = ('.py','.sql','.bat','.ps1','.yml','.yaml')
SKIP = {'venv','.git','node_modules','__pycache__','data_backup'}
TARGETS = ['price_ticks','signals_snapshot_pre_tz_migration',
           'outcomes_archive_pre_v06','signals_backup_pre_timezone_migration']
files=[]
for dp,dn,fn in os.walk(ROOT):
    dn[:] = [d for d in dn if d not in SKIP]
    for n in fn:
        if n.endswith(EXT): files.append(os.path.join(dp,n))
print("files scanned:", len(files))
mut = re.compile(r'\b(UPDATE|DELETE\s+FROM|TRUNCATE)\b', re.I)
for t in TARGETS:
    print("")
    print("=== " + t + " ===")
    refs=[]; hits=[]
    for p in files:
        try: s=open(p,encoding='utf-8',errors='ignore').read()
        except Exception: continue
        if t not in s: continue
        rel=os.path.relpath(p,ROOT); refs.append(rel)
        for m in mut.finditer(s):
            w = s[max(0,m.start()-140): m.start()+300]
            if t in w:
                ln = s[:m.start()].count("\n")+1
                hits.append((rel, ln, " ".join(w.split())[:230]))
    print("  files referencing (" + str(len(refs)) + "): " + ", ".join(refs))
    if hits:
        for h in hits[:25]: print("  MUTATION " + h[0] + ":" + str(h[1]) + " | " + h[2])
    else:
        print("  no UPDATE/DELETE/TRUNCATE statement near this table name")
