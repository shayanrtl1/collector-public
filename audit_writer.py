import re, os
ROOT=os.path.dirname(os.path.abspath(__file__))
SELF=os.path.basename(__file__)
SKIP={'venv','.git','node_modules','__pycache__','data_backup'}
PAT=re.compile(r'on_conflict_do_update|DO\s+UPDATE|\.merge\(|delete-orphan|\.delete\(|bulk_update', re.I)
print("=== writer + mutation patterns (PriceTick OR price_ticks) ===")
for dp,dn,fn in os.walk(ROOT):
    dn[:]=[d for d in dn if d not in SKIP]
    for n in fn:
        if not n.endswith(('.py','.sql')) or n==SELF: continue
        p=os.path.join(dp,n); rel=os.path.relpath(p,ROOT)
        try: s=open(p,encoding='utf-8',errors='ignore').read()
        except Exception: continue
        if 'price_ticks' not in s and 'PriceTick' not in s: continue
        for m in PAT.finditer(s):
            ln=s[:m.start()].count("\n")+1
            w=" ".join(s[max(0,m.start()-100):m.start()+200].split())
            print("  "+rel+":"+str(ln)+" | "+w[:210])
print("")
print("=== PriceTick class (exact) ===")
mp=os.path.join(ROOT,'src','database','models.py')
s=open(mp,encoding='utf-8',errors='ignore').read()
m=re.search(r'__tablename__\s*=\s*["\']price_ticks["\']', s)
if m:
    st=s.rfind('class ',0,m.start())
    nxt=s.find('\nclass ', m.end())
    print(s[st: nxt if nxt>0 else st+1800])
else:
    print("PriceTick class not found by __tablename__")
