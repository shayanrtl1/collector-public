import re, os
ROOT=os.path.dirname(os.path.abspath(__file__))
SKIP={'venv','.git','node_modules','__pycache__','data_backup'}
PAT=re.compile(r'on_conflict_do_update|on_conflict_do_nothing|DO\s+UPDATE|\.merge\(|upsert|bulk_update|\.update\(', re.I)
hits=[]
for dp,dn,fn in os.walk(ROOT):
    dn[:]=[d for d in dn if d not in SKIP]
    for n in fn:
        if not n.endswith(('.py','.sql')): continue
        p=os.path.join(dp,n); rel=os.path.relpath(p,ROOT)
        try: s=open(p,encoding='utf-8',errors='ignore').read()
        except Exception: continue
        if 'price_ticks' not in s and 'PriceTick' not in s: continue
        for m in PAT.finditer(s):
            ln=s[:m.start()].count("\n")+1
            w=" ".join(s[max(0,m.start()-120):m.start()+220].split())
            hits.append((rel,ln,w[:240]))
print("=== upsert/merge/update patterns in files touching price_ticks ===")
for h in hits: print("  "+h[0]+":"+str(h[1])+" | "+h[2])
if not hits: print("  none found")
print("")
print("=== PriceTick model block ===")
mp=os.path.join(ROOT,'src','database','models.py')
if os.path.exists(mp):
    s=open(mp,encoding='utf-8',errors='ignore').read()
    i=s.find('price_ticks')
    if i>=0:
        st=s.rfind('class ',0,i)
        print(s[st:st+1600] if st>=0 else s[max(0,i-400):i+1200])
