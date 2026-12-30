"""Static, non-executing scanner for untrusted trading artefacts (D-002).

Never executes, loads or imports any scanned file. Reads bytes only.
Usage:  uv run --no-project --with pefile python -I static_scan.py <root> <out_dir>
Outputs:
  bin_scan.csv   - PE (DLL/EXE) facts: hashes, imports of interest, URLs/IPs in strings
  ex_scan.csv    - compiled MQL (.ex4/.ex5): hashes, DLL names / URLs found in strings
  src_findings.csv - source (.mq4/.mq5/.mqh/.pine/.txt-pine) rule hits with file:line
  lnk_url.csv    - .lnk / .url shortcut targets
"""
import csv
import hashlib
import os
import re
import sys

import pefile  # noqa: E402  (parsing only; no loading)

sys.stdout.reconfigure(encoding="utf-8")
ROOT, OUT = sys.argv[1], sys.argv[2]
os.makedirs(OUT, exist_ok=True)

URL_RE = re.compile(rb"https?://[\x21-\x7e]{4,200}")
IP_RE = re.compile(rb"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
DLL_RE = re.compile(rb"[A-Za-z0-9_.\-]{2,60}\.dll", re.I)

# Imports that matter for an EA helper DLL/EXE: network, process, registry, credential, crypto, anti-analysis
SUSPICIOUS_IMPORTS = {
    "network": {"internetopena", "internetopenw", "internetopenurla", "internetopenurlw", "httpsendrequesta",
                "httpsendrequestw", "internetconnecta", "internetconnectw", "urldownloadtofilea", "urldownloadtofilew",
                "winhttpopen", "winhttpsendrequest", "winhttpconnect", "wsastartup", "connect", "send", "recv",
                "gethostbyname", "getaddrinfo", "internetreadfile"},
    "process": {"createprocessa", "createprocessw", "shellexecutea", "shellexecutew", "shellexecuteexa",
                "shellexecuteexw", "winexec", "createremotethread", "virtualallocex", "writeprocessmemory"},
    "registry": {"regsetvalueexa", "regsetvalueexw", "regcreatekeyexa", "regcreatekeyexw", "regdeletekeya",
                 "regdeletekeyw", "regopenkeyexa", "regopenkeyexw"},
    "credential": {"cryptunprotectdata", "credreada", "credreadw", "credenumeratea", "credenumeratew"},
    "anti_analysis": {"isdebuggerpresent", "checkremotedebuggerpresent"},
}

# MQL / Pine source rules: (id, severity, regex, meaning)
SRC_RULES = [
    ("MQL-DLL-IMPORT", "High", r"#import\s+\"[^\"]+\.dll\"", "DLL import: arbitrary native code"),
    ("MQL-IMPORT", "Medium", r"#import\s+\"[^\"]+\"", "external library import"),
    ("MQL-WEBREQUEST", "High", r"\bWebRequest\s*\(", "HTTP request from EA"),
    ("MQL-SOCKET", "High", r"\bSocket(Create|Connect|Send|TlsSend)\s*\(", "raw socket I/O"),
    ("MQL-SENDMAIL-FTP", "Medium", r"\b(SendMail|SendFTP|SendNotification)\s*\(", "outbound message channel"),
    ("WIN-SHELL", "Critical", r"\b(ShellExecute[AW]?|WinExec|CreateProcess[AW]?)\b", "process execution"),
    ("WIN-REGISTRY", "High", r"\bReg(Open|Set|Create|Delete)\w*\b", "registry access"),
    ("WIN-URLDOWNLOAD", "Critical", r"\bURLDownloadToFile[AW]?\b|\bInternetOpen(Url)?[AW]?\b", "native download/network"),
    ("MQL-FILE-WRITE", "Low", r"\bFile(Open|Write|WriteString|Delete|Move|Copy)\s*\(", "file system operation"),
    ("MQL-ACCOUNT-ID", "Info", r"\bAccount(Number|InfoInteger\s*\(\s*ACCOUNT_LOGIN)", "reads account login (often licensing)"),
    ("MQL-ACCOUNT-SERVER", "Info", r"\bAccount(Server|Company|Name)\s*\(|ACCOUNT_SERVER|ACCOUNT_COMPANY", "reads broker/server identity"),
    ("LICENSE-EXPIRY", "Medium", r"(TimeCurrent|TimeLocal)\s*\(\s*\)\s*[<>]=?\s*(D'|\d{9,})", "time-bomb / expiry check"),
    ("LICENSE-ACCOUNT-LOCK", "Medium", r"Account(Number|InfoInteger\s*\(\s*ACCOUNT_LOGIN\s*\))\s*\)?\s*!?=", "account-locked licence check"),
    ("OBFUSCATION", "Medium", r"[A-Za-z0-9+/]{200,}={0,2}", "long base64-like blob"),
    ("MQL-TERMINAL-PATH", "Low", r"TERMINAL_(DATA_|COMMONDATA_)?PATH", "reads terminal paths"),
    ("MQL-DLL-ALLOWED", "Info", r"TERMINAL_DLLS_ALLOWED|MQL_DLLS_ALLOWED", "checks whether DLLs are allowed"),
    ("RISK-MARTINGALE", "Info", r"(?i)\b(martin|multiplier|lot_?mult|lotexponent|LotExponent)\w*", "lot multiplication (martingale/grid)"),
    ("RISK-NO-SL", "Info", r"(?i)\b(stoploss|sl)\s*=\s*0\b", "stop-loss default 0"),
    # REVIEW RV-06: match positional use too, e.g. security(sym, tf, expr, barmerge.gaps_off, barmerge.lookahead_on)
    ("PINE-REQUEST-SECURITY-LOOKAHEAD", "Medium", r"barmerge\.lookahead_on", "Pine look-ahead enabled (repaint / future leak unless value is offset by [1])"),
    ("MQL-IMPORT-EX", "Medium", r"#import\s+\"[^\"]+\.ex[45]\"", "imports a compiled MQL library (closed code)"),
    ("WIN-SHELL32-IMPORT", "Critical", r"#import\s+\"(shell32|kernel32|wininet|urlmon|ws2_32)(\.dll)?\"", "imports Windows DLL with process/network capability"),
    ("PINE-REQUEST-SECURITY", "Info", r"request\.security\s*\(|\bsecurity\s*\(", "MTF request (check repaint)"),
]
SRC_RULES_C = [(i, s, re.compile(p, re.I if i not in ("OBFUSCATION",) else 0), m) for i, s, p, m in SRC_RULES]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def strings_hits(data):
    urls = sorted({u.decode("ascii", "ignore")[:120] for u in URL_RE.findall(data)})[:8]
    ips = sorted({i.decode() for i in IP_RE.findall(data) if not i.startswith((b"0.", b"1.0", b"2.0"))})[:8]
    return urls, ips


def utf16_to_ascii(data):
    # MQL5 ex5 and many PE resources keep strings as UTF-16LE; strip zero bytes for a second pass
    return data.replace(b"\x00", b"")


bins, exs, srcs, links = [], [], [], []
for dp, _, fns in os.walk(ROOT):
    for fn in fns:
        p = os.path.join(dp, fn)
        rel = os.path.relpath(p, ROOT)
        ext = fn.rsplit(".", 1)[-1].lower() if "." in fn else ""
        try:
            if ext in ("dll", "exe"):
                data = open(p, "rb").read()
                row = {"file": rel, "size": len(data), "sha256": sha256(p), "pe": "", "arch": "", "net": "",
                       "process": "", "registry": "", "credential": "", "anti_analysis": "", "imported_dlls": "",
                       "signed": "", "urls": "", "ips": "", "note": ""}
                try:
                    pe = pefile.PE(p, fast_load=True)
                    pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"],
                                                           pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_SECURITY"]])
                    row["pe"] = "yes"
                    row["arch"] = {0x14c: "x86", 0x8664: "x64"}.get(pe.FILE_HEADER.Machine, hex(pe.FILE_HEADER.Machine))
                    imps, cats = [], {k: set() for k in SUSPICIOUS_IMPORTS}
                    for e in getattr(pe, "DIRECTORY_ENTRY_IMPORT", []):
                        imps.append(e.dll.decode(errors="ignore"))
                        for imp in e.imports:
                            n = (imp.name or b"").decode(errors="ignore").lower()
                            for c, names in SUSPICIOUS_IMPORTS.items():
                                if n in names:
                                    cats[c].add(n)
                    row["imported_dlls"] = ";".join(sorted(set(imps)))[:300]
                    for c in cats:
                        row["net" if c == "network" else c] = ";".join(sorted(cats[c]))
                    sec = pe.OPTIONAL_HEADER.DATA_DIRECTORY[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_SECURITY"]]
                    row["signed"] = "authenticode-present" if sec.Size else "unsigned"
                    if "mscoree.dll" in row["imported_dlls"].lower():
                        row["note"] = ".NET assembly (imports via CLR; P/Invoke not visible here)"
                except pefile.PEFormatError as ex:
                    row["pe"] = f"not-PE ({ex})"[:80]
                u, i = strings_hits(data + utf16_to_ascii(data))
                row["urls"], row["ips"] = " ".join(u), " ".join(i)
                bins.append(row)
            elif ext in ("ex4", "ex5"):
                data = open(p, "rb").read()
                flat = data + utf16_to_ascii(data)
                dlls = sorted({d.decode(errors="ignore").lower() for d in DLL_RE.findall(flat)})
                u, i = strings_hits(flat)
                exs.append({"file": rel, "size": len(data), "sha256": sha256(p), "dll_names": ";".join(dlls)[:300],
                            "urls": " ".join(u), "ips": " ".join(i)})
            elif ext in ("mq4", "mq5", "mqh", "pine", "txt"):
                raw = open(p, "rb").read()
                if ext == "txt" and not re.search(rb"//@version|indicator\(|strategy\(|study\(", raw[:4000]):
                    continue
                txt = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8", "ignore")
                for ln, line in enumerate(txt.splitlines(), 1):
                    s = line.strip()
                    if s.startswith("//") and not s.startswith("//@"):
                        continue
                    for rid, sev, rx, meaning in SRC_RULES_C:
                        if rx.search(line):
                            srcs.append({"file": rel, "line": ln, "rule": rid, "severity": sev, "meaning": meaning,
                                         "code": s[:160]})
            elif ext in ("lnk", "url"):
                data = open(p, "rb").read()
                flat = utf16_to_ascii(data)
                tgt = re.findall(rb"(?:URL=|[A-Za-z]:\\)[\x20-\x7e]{3,200}", flat)
                links.append({"file": rel, "type": ext, "target": " | ".join(t.decode(errors="ignore") for t in tgt[:3])[:250]})
        except Exception as ex:  # keep scanning; record failure
            srcs.append({"file": rel, "line": 0, "rule": "SCAN-ERROR", "severity": "Info", "meaning": str(ex)[:100], "code": ""})


def dump(name, rows):
    if not rows:
        open(os.path.join(OUT, name), "w").close()
        return
    with open(os.path.join(OUT, name), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


dump("bin_scan.csv", bins)
dump("ex_scan.csv", exs)
dump("src_findings.csv", srcs)
dump("lnk_url.csv", links)
print(f"PE: {len(bins)} | ex4/ex5: {len(exs)} | source hits: {len(srcs)} | lnk/url: {len(links)}")
