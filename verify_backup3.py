# verify_backup3.py -- read-only verification of a v3 backup zip.
import os, sys, json, struct, hashlib, zipfile, time

ROOT = os.path.dirname(os.path.abspath(__file__))
SIG = b'PGCOPY\n\xff\r\n\0'


class HashReader:
    def __init__(self, fh):
        self.fh = fh
        self.h = hashlib.sha256()

    def read(self, n=-1):
        b = self.fh.read(n)
        self.h.update(b)
        return b

    def digest(self):
        return self.h.hexdigest()


def count_rows(r):
    if r.read(11) != SIG:
        return None, "BAD_SIGNATURE"
    if len(r.read(4)) != 4:
        return None, "TRUNC_FLAGS"
    b = r.read(4)
    if len(b) != 4:
        return None, "TRUNC_EXTLEN"
    ext = struct.unpack('!i', b)[0]
    if ext:
        r.read(ext)
    rows = 0
    while True:
        b = r.read(2)
        if len(b) != 2:
            return rows, "NO_TRAILER"
        n = struct.unpack('!h', b)[0]
        if n == -1:
            return rows, "OK"
        if n < 0:
            return rows, "BAD_FIELDCOUNT"
        for _ in range(n):
            lb = r.read(4)
            if len(lb) != 4:
                return rows, "TRUNC_FIELDLEN"
            L = struct.unpack('!i', lb)[0]
            if L == -1:
                continue
            if L < 0:
                return rows, "BAD_FIELDLEN"
            left = L
            while left:
                chunk = r.read(min(left, 1 << 20))
                if not chunk:
                    return rows, "TRUNC_DATA"
                left -= len(chunk)
        rows += 1


def main():
    base = os.path.join(ROOT, "data_backup")
    zips = sorted([f for f in os.listdir(base)
                   if f.startswith("logical_") and f.endswith(".zip")])
    if not zips:
        print("no backup zip found in " + base)
        return
    zp = os.path.join(base, sys.argv[1] if len(sys.argv) > 1 else zips[-1])
    print("verifying: " + zp)
    print("size MB  : " + str(round(os.path.getsize(zp) / 1048576.0, 2)))
    print("")

    t0 = time.time()
    with zipfile.ZipFile(zp) as z:
        man = json.loads(z.read("_manifest.json").decode("utf-8"))
        sha = json.loads(z.read("_sha256.json").decode("utf-8"))
        members = [n for n in z.namelist() if n.endswith(".bin")]

        per_table = {}
        bad_hash = []
        bad_struct = []
        for n in sorted(members):
            with z.open(n) as fh:
                r = HashReader(fh)
                cnt, status = count_rows(r)
                dg = r.digest()
            if sha.get(n) != dg:
                bad_hash.append(n)
            if status != "OK":
                bad_struct.append((n, status))
            tbl = n[:-4].split(".part")[0]
            per_table[tbl] = per_table.get(tbl, 0) + (cnt or 0)
            print("  " + n.ljust(46) + str(cnt).rjust(9) +
                  "  " + status + ("  HASH_OK" if sha.get(n) == dg else "  HASH_FAIL"))

    print("")
    print("=== ROW COUNT vs MANIFEST ===")
    mism = []
    for t, info in sorted(man["tables"].items()):
        got = per_table.get(t, 0)
        lo = info["rows_at_plan"]; hi = info["rows_at_end"]
        ok = (lo <= got <= hi)
        if not ok:
            mism.append((t, lo, hi, got))
        print("  " + t.ljust(42) + "plan=" + str(lo).rjust(9) + "  end=" + str(hi).rjust(9) + "  drift=" + str(hi-lo).rjust(5) +
              "  backup=" + str(got).rjust(9) + ("  OK" if ok else "  MISMATCH"))

    print("")
    print("=== VERDICT ===")
    print("  files checked   : " + str(len(members)))
    print("  hash failures   : " + str(len(bad_hash)))
    print("  struct failures : " + str(len(bad_struct)))
    print("  count mismatches: " + str(len(mism)))
    print("  total rows backup: " + str(sum(per_table.values())))
    print("  total rows plan   : " + str(sum(i['rows_at_plan'] for i in man['tables'].values())))
    verdict = (not bad_hash and not bad_struct and not mism)
    print("  BACKUP VERIFIED : " + str(verdict))
    if bad_hash:
        print("  BAD HASH: " + str(bad_hash))
    if bad_struct:
        print("  BAD STRUCT: " + str(bad_struct))
    if mism:
        print("  MISMATCH: " + str(mism))
    print("  elapsed sec     : " + str(round(time.time() - t0, 1)))


main()