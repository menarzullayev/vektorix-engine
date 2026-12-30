import sys, os, csv, pefile, hashlib
sys.stdout.reconfigure(encoding="utf-8")
root = sys.argv[1]; seen = {}
for dp, _, fns in os.walk(root):
    for fn in fns:
        if not fn.lower().endswith((".dll", ".exe")) or fn.startswith("._"): continue
        p = os.path.join(dp, fn); h = hashlib.sha256(open(p, "rb").read()).hexdigest()
        if h in seen: seen[h][1].append(fn); continue
        try:
            pe = pefile.PE(p)
            secs = [(s.Name.rstrip(b"\x00").decode(errors="ignore"), round(s.get_entropy(), 2)) for s in pe.sections]
            nimp = sum(len(e.imports) for e in getattr(pe, "DIRECTORY_ENTRY_IMPORT", []))
            exps = [e.name.decode(errors="ignore") for e in getattr(getattr(pe, "DIRECTORY_ENTRY_EXPORT", None), "symbols", []) if e.name][:12]
            ts = pe.FILE_HEADER.TimeDateStamp
            seen[h] = (p, [fn], secs, nimp, exps, ts)
        except Exception as ex:
            seen[h] = (p, [fn], [("ERR", str(ex)[:40])], -1, [], 0)
for h, (p, names, secs, nimp, exps, ts) in sorted(seen.items(), key=lambda x: x[1][1][0].lower()):
    hi = max((e for _, e in secs if isinstance(e, float)), default=0)
    print(f"{names[0][:34]:34s} dup={len(names)-1} sha={h[:12]} imports={nimp:4d} maxEntropy={hi:4.2f} secs={','.join(n for n,_ in secs)[:40]} exports={';'.join(exps)[:110]}")
