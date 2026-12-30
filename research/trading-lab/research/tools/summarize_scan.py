import csv, sys, collections
sys.stdout.reconfigure(encoding="utf-8")
BS = chr(92)
def base(p): return p.replace(BS, "/").split("/")[-1]
def load(n): return list(csv.DictReader(open(f"scan/{n}", encoding="utf-8"))) + list(csv.DictReader(open(f"scan_loose/{n}", encoding="utf-8")))
b = load("bin_scan.csv")
print("=== PE:", len(b), "| noyob sha256:", len({r["sha256"] for r in b}))
seen = set()
for r in sorted(b, key=lambda r: base(r["file"]).lower()):
    if r["sha256"] in seen: continue
    seen.add(r["sha256"])
    flags = [f"{k}:{r[k]}" for k in ("net", "process", "registry", "credential", "anti_analysis") if r[k]]
    print(f"- {base(r['file'])[:36]:36s} {r['arch']:4s} {r['signed'][:9]:9s} {'NET' if r['note'] else '   '} | {'; '.join(flags)[:160]} | {r['urls'][:80]}")
ex = {r["sha256"]: r for r in load("ex_scan.csv")}
print("\n=== ex4/ex5 noyob:", len(ex))
dl = collections.Counter()
for r in ex.values():
    for d in filter(None, r["dll_names"].split(";")): dl[d] += 1
print("DLL nomi bor:", sum(1 for r in ex.values() if r["dll_names"]), "| URL bor:", sum(1 for r in ex.values() if r["urls"]))
print("DLL nomlari:", dl.most_common(20))
u = collections.Counter()
for r in ex.values():
    for x in r["urls"].split(): u[x.split("/")[2] if x.count("/") >= 2 else x] += 1
print("ex ichidagi URL domenlari:", u.most_common(15))
s = load("src_findings.csv")
print("\n=== manba topilmalari:", len(s))
print(collections.Counter(r["severity"] for r in s))
print(collections.Counter(r["rule"] for r in s).most_common(20))
print("\nCritical/High (fayl:qator):")
for r in s:
    if r["severity"] in ("Critical", "High"):
        print(f"  [{r['severity']}] {r['rule']} {base(r['file'])}:{r['line']} | {r['code'][:90]}")
l = list(csv.DictReader(open("scan/lnk_url.csv", encoding="utf-8")))
print("\n=== lnk:", [ (base(r['file']), r['target'][:150]) for r in l if r['type']=='lnk'])
d = collections.Counter()
for r in l:
    if r["type"] == "url":
        t = r["target"].replace("URL=", "")
        d[t.split("/")[2] if t.count("/") >= 2 else t] += 1
print("url domenlari:", d.most_common(10))
