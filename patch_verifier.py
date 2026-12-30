import sys
p="verify_backup3.py"
s=open(p,encoding="utf-8-sig").read()
reps=[
 ('exp = info["rows_at_end"]', 'lo = info["rows_at_plan"]; hi = info["rows_at_end"]'),
 ('ok = (got == exp)', 'ok = (lo <= got <= hi)'),
 ('mism.append((t, exp, got))', 'mism.append((t, lo, hi, got))'),
 ('"manifest=" + str(exp).rjust(9)',
  '"plan=" + str(lo).rjust(9) + "  end=" + str(hi).rjust(9) + "  drift=" + str(hi-lo).rjust(5)'),
 ("sum(i['rows_at_end'] for i in man['tables'].values())",
  "sum(i['rows_at_plan'] for i in man['tables'].values())"),
 ('"  total rows manifest: "', '"  total rows plan   : "'),
]
for a,b in reps:
    if a not in s:
        print("MISS: "+a[:70]); sys.exit(1)
    s=s.replace(a,b)
open(p,"w",encoding="utf-8",newline="").write(s)
print("patched OK - invariant is now plan <= backup <= end")
