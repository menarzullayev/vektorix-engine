"""Build DATA_QUALITY_REPORT.md from INGESTION_MANIFEST.json (deterministic, no network).

Usage: python make_quality_report.py <INGESTION_MANIFEST.json> <out.md> [--free-gb N] [--reserve-gb 15]
"""
import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")


def gb(x: float) -> str:
    return f"{x / 1e9:.2f} GB"


def pct(a: int, b: int) -> str:
    return f"{100.0 * a / b:.2f}%" if b else "—"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("manifest", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--free-gb", type=float, default=None)
    ap.add_argument("--reserve-gb", type=float, default=15.0)
    ap.add_argument("--gaps", type=Path, default=None, help="gaps_catalog.json from scripts/exness_gaps.py")
    a = ap.parse_args()
    m = json.loads(a.manifest.read_text(encoding="utf-8"))
    E = m["entries"]
    L: list[str] = []
    w = L.append

    w("# DATA_QUALITY_REPORT — Exness tick dataset\n")
    w(f"**Manifest:** `{a.manifest.name}` · **pipeline_version:** {m['pipeline_version']} · **source:** {m['source']} · **provenance:** `{m['provenance_status']}` (qarang `DATASET_PROVENANCE.md`)")
    w("Barcha sonlar manifestdan olingan; hech qanday qator o'chirilmagan (rows_raw = Parquet qatorlari). Flaglar maslahat xarakterida.\n")

    w("## 1. Umumiy")
    w(f"| Ko'rsatkich | Qiymat |\n|---|---|\n| Fayllar | {m['files']} |\n| rows_raw | {m['rows_raw']:,} |\n| rows_dedup (dublikatsiz) | {m['rows_dedup']:,} (dublikat: {m['rows_raw'] - m['rows_dedup']:,}) |")
    w(f"| status | {', '.join(f'{k}: {v}' for k, v in sorted(m['by_status'].items()))} |\n| timestamp aniqligi | {', '.join(f'{k}: {v} fayl' for k, v in sorted(m['by_ts_precision'].items()))} |\n")

    w("## 2. Timestamp aniqligi — instrument × yil (REVIEW/ChatGPT talabi #2)")
    prec: dict[tuple[str, int], dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for e in E:
        prec[(e["symbol"], e["year"])][e["ts_precision"]] += 1
    years = sorted({e["year"] for e in E})
    syms = sorted({e["symbol"] for e in E})
    w("| Yil | " + " | ".join(syms) + " |\n|---|" + "---|" * len(syms))
    for y in years:
        cells = []
        for s in syms:
            d = prec.get((s, y))
            cells.append("—" if not d else ", ".join(f"{k} ×{v}" for k, v in sorted(d.items())))
        w(f"| {y} | " + " | ".join(cells) + " |")
    first_ms = {s: min((e["year"] * 100 + e["month"]) for e in E if e["symbol"] == s and e["ts_precision"] == "millisecond") for s in syms if any(e["symbol"] == s and e["ts_precision"] == "millisecond" for e in E)}
    w("\nBirinchi millisekund-aniqlikdagi oy: " + (", ".join(f"{s} {v // 100}-{v % 100:02d}" for s, v in sorted(first_ms.items())) or "yo'q") + ". `second` fayllar millisekund tick bilan **aralashtirilmasligi** kerak (backtest ts_precision metadatasini o'qiydi).\n")

    w("## 2b. Bir xil timestamp ostidagi tick'lar (soniya ichidagi tartib) va matn tiklanishi")
    tie: dict[tuple[str, int], dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for e in E:
        k = (e["symbol"], e["year"])
        tie[k]["rows"] += e["rows_raw"]
        tie[k]["distinct"] += e["ts_distinct"]
        tie[k]["tie_rows"] += e["ts_tie_rows"]
        tie[k]["max"] = max(tie[k]["max"], e["max_rows_per_ts"])
        tie[k]["rt"] += sum(e["roundtrip_mismatch"].values())
        tie[k]["seq_bad"] += 0 if e["seq_ok"] else 1
    w("| Instrument | Yil | Qator | Noyob timestamp | Qator/timestamp | Tie qatorlar | Max qator/timestamp | Roundtrip nomuvofiqlik | seq xato fayllar |\n|---|---|---|---|---|---|---|---|---|")
    for (sym, y), d in sorted(tie.items()):
        w(f"| {sym} | {y} | {d['rows']:,} | {d['distinct']:,} | {d['rows'] / d['distinct']:.2f} | {d['tie_rows']:,} ({pct(d['tie_rows'], d['rows'])}) | {d['max']} | {d['rt']} | {d['seq_bad']} |")
    w("\n- Soniya aniqligidagi (2016) fayllarda soniyada bir nechta **haqiqiy tick** bor; ularning tartibi `seq` ustunida (manba qator tartibi). Soniya ichidagi **vaqt** tiklanmaydi.")
    w("- **Dublikat flagi ehtiyoti:** qirqilgan timestampli fayllarda bir xil (ts, bid, ask) qator haqiqiy ketma-ket bir xil kotirovka bo'lishi mumkin (INFERENCE) — uni 'xato' deb emas, maslahat sifatida o'qing.")
    w("- **Roundtrip:** Parquet'dagi qiymatlardan CSV matni qayta yasalib, asl bilan solishtirildi; 0 = matn aynan tiklanadi.\n")

    w("## 3. Flaglar — instrument × yil")
    agg: dict[tuple[str, int], dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for e in E:
        k = (e["symbol"], e["year"])
        agg[k]["rows"] += e["rows_raw"]
        agg[k]["dedup"] += e["rows_dedup"]
        agg[k]["outliers"] += e["outlier_rows"]
        for name, v in e["flag_counts"].items():
            agg[k][name] += v
    w("| Instrument | Yil | Qator | Dublikat | float_noise | off_grid | spread_outlier | jump_outlier | holiday | crossed | non_monotonic |\n|---|---|---|---|---|---|---|---|---|---|---|")
    for (s, y), d in sorted(agg.items()):
        w(f"| {s} | {y} | {d['rows']:,} | {d['duplicate']:,} ({pct(d['duplicate'], d['rows'])}) | {d['float_noise']:,} ({pct(d['float_noise'], d['rows'])}) | {d['off_grid']:,} | {d['spread_outlier']:,} ({pct(d['spread_outlier'], d['rows'])}) | {d['jump_outlier']:,} | {d['holiday_window']:,} | {d['crossed']:,} | {d['non_monotonic']:,} |")
    w("\n- **float_noise:** raw float on-grid qiymatdan < 1e-9 farq qiladi (representation shovqini); **off_grid > 0 bo'lmasa** sub-pip narx yo'q. Raw qiymat saqlangan, scaled int32 narx alohida ustunda.")
    w("- **spread_outlier** — yuqori-recall maslahat flagi (spread > 8× shu faylning shu sessiyasi medianidan). Haqiqiy keng spreadlar ham tushadi; backtest ularni baribir modellashtirishi kerak. 'Yomon kotirovka'ni chiqarib tashlash siyosati strategiya darajasida tanlanadi (raw spread saqlangan).")
    w("- **jump_outlier:** ≤5 daqiqa ichida |Δmid| > 0.2%; **holiday_window:** 24-dek 12:00 UTC … 1-yan (eksperimental evristika).\n")

    if a.gaps and a.gaps.exists():
        gc = json.loads(a.gaps.read_text(encoding="utf-8"))
        w("## 4. Ma'lumot teshiklari katalogi (kalendar bo'yicha tasniflangan; hech narsa to'ldirilmagan)")
        w(f"Kalendar versiyasi: {gc['calendar_version']} · >{gc['min_gap_minutes']} daqiqalik teshiklar: {gc['gaps_total']:,} · tur bo'yicha: " + ", ".join(f"{k}: {v}" for k, v in sorted(gc["by_kind"].items())))
        w("\n| Instrument | " + " | ".join(["WEEKEND", "DAILY_BREAK", "MICRO_GAP", "HOLIDAY_CANDIDATE", "SOURCE_GAP", "INSTRUMENT_GAP"]) + " |\n|---|---|---|---|---|---|---|")
        for sym, c in sorted(gc["by_symbol_kind"].items()):
            w(f"| {sym} | " + " | ".join(str(c.get(k, 0)) for k in ["WEEKEND", "DAILY_BREAK", "MICRO_GAP", "HOLIDAY_CANDIDATE", "SOURCE_GAP", "INSTRUMENT_GAP"]) + " |")
        w("\n**SOURCE_GAP** = tushuntirilmagan va kamida 2 instrumentda bir vaqtda (arxiv/feed bo'yicha uzilish); **INSTRUMENT_GAP** = bitta instrumentda tushuntirilmagan; **HOLIDAY_CANDIDATE** — AQSh bayrami jadvaliga o'xshash (INFERENCE).")
        w("Siyosat: teshiklar **to'ldirilmaydi** (forward-fill va sintetik tick yo'q); backtest ularni 'ma'lumot yo'q' deb hisoblaydi.\n")
        w("| Tur | Instrument | Boshlanishi (UTC) | Tugashi (UTC) | Soat |\n|---|---|---|---|---|")
        for g in [g for g in gc["notable_gaps"] if g["kind"] in ("SOURCE_GAP", "INSTRUMENT_GAP", "HOLIDAY_CANDIDATE")][:40]:
            w(f"| {g['kind']} | {g['symbol']} | {g['start']} | {g['end']} | {g['hours']} |")
        w("")
    else:
        w("## 4. Ma'lumot teshiklari\n`--gaps` berilmagan: ingest metadatasidagi tushuntirilmagan teshiklar (kalendarsiz) quyida.\n")
        gaps = [(g["hours"], e["symbol"], e["year"], e["month"], g) for e in E for g in e["gaps_unexplained"]]
        gaps.sort(reverse=True)
        w("| Soat | Instrument | Boshlanishi | Tugashi |\n|---|---|---|---|")
        for h, sym, y, mo, g in gaps[:25]:
            w(f"| {h} | {sym} {y}-{mo:02d} | {g['start'][:19]} | {g['end'][:19]} |")
        w("")

    w("## 5. Disk byudjeti (ChatGPT talabi #7)")
    z, c, p = m["zip_bytes"], m["csv_bytes"], m["parquet_bytes"]
    w(f"| Qatlam | Hajm | Izoh |\n|---|---|---|\n| Raw ZIP | {gb(z)} | o'zgartirilmaydi |\n| Ochilgan CSV (diskka yozilmaydi) | {gb(c)} | ZIP'ning {c / z:.1f}× i — oqim sifatida o'qiladi |\n| Curated Parquet (zstd) | {gb(p)} | ZIP'ning {p / z:.2f}× i; {p / c * 100:.1f}% CSV'dan |\n| **Diskda jami (ZIP + Parquet)** | **{gb(z + p)}** | CSV chiqarilganda +{gb(c)} bo'lardi |")
    if a.free_gb is not None:
        w(f"\nBo'sh joy: {a.free_gb:.1f} GB · zaxira qoidasi: ≥ {a.reserve_gb:.0f} GB · {'✅ saqlangan' if a.free_gb >= a.reserve_gb else '❌ BUZILGAN'}")
    w("")

    w("## 6. Fayl bo'yicha holat (status ≠ OK bo'lganlar sababi bilan)")
    reasons: dict[str, int] = defaultdict(int)
    for e in E:
        for r in e["reasons"]:
            reasons[r] += 1
    w("| Sabab | Fayllar soni |\n|---|---|")
    for r, v in sorted(reasons.items(), key=lambda t: -t[1]):
        w(f"| {r} | {v} |")
    fails = [e["file"] for e in E if e["status"] == "FAIL"]
    w(f"\nFAIL fayllar: {', '.join(fails) if fails else 'yo`q'}.\n")

    w("## 7. Cheklovlar")
    w("- Ma'lumot `unverified_source`: mirror rasmiyligi va foydalanish shartlari hal bo'lmagan. Mustaqil manba bilan solishtirilmagan.\n- Bu hisobot faqat **ma'lumot sifati**ni o'lchaydi; strategiya foydasi haqida hech narsa demaydi.\n- Rollover/bayram bo'shliqlari va keng spreadlar haqiqiy bozor xususiyati bo'lishi mumkin; backtest ularni modellashi kerak.")
    a.out.write_text("\n".join(L) + "\n", encoding="utf-8")
    print("yozildi:", a.out, f"({len(L)} qator)")


if __name__ == "__main__":
    main()
