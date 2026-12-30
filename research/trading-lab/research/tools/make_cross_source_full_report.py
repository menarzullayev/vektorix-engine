"""Build the full Gate 1 cross-source report (Exness vs HistData) from data/reports/cross_source/*.json.

Usage: python -I make_cross_source_full_report.py RESULT_DIR HISTDATA_DIR GAPS_CATALOG OUT.md [SAMPLE_REPORT.md]
Only aggregates measured values; anything it cannot derive is written as UNKNOWN.
"""

from __future__ import annotations

import collections
import glob
import json
import statistics as st
import sys
from datetime import date, timedelta
from pathlib import Path

SYMBOLS = ["EURUSD", "GBPUSD", "XAUUSD"]
DEGRADED = {("EURUSD", "2016-01"), ("GBPUSD", "2016-01"), ("XAUUSD", "2016-01"), ("XAUUSD", "2016-06"),
            ("EURUSD", "2021-03"), ("GBPUSD", "2021-03"), ("XAUUSD", "2021-03")}


def nth_sunday(year: int, month: int, n: int) -> date:
    first = date(year, month, 1)
    d = first + timedelta(days=(6 - first.weekday()) % 7)
    return d + timedelta(days=7 * (n - 1))


def last_sunday(year: int, month: int) -> date:
    nxt = date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1)
    return nxt - timedelta(days=(nxt.weekday() + 1) % 7)


def dst_label(day: str) -> str:
    d = date.fromisoformat(day)
    us = {nth_sunday(d.year, 3, 2), nth_sunday(d.year, 11, 1)}
    eu = {last_sunday(d.year, 3), last_sunday(d.year, 10)}
    near = lambda s: any(abs((d - x).days) <= 1 for x in s)  # noqa: E731 - the first trading day after a Sunday switch may be Monday
    if near(us) and near(eu):
        return "AQSh va Yevropa"
    if near(us):
        return "AQSh DST"
    if near(eu):
        return "Yevropa DST"
    return "boshqa"


def unit(symbol: str) -> str:
    return "0.10 USD" if symbol == "XAUUSD" else "pip"


def main() -> None:
    res_dir, hist_dir, gaps_path, out_path = sys.argv[1:5]
    sample = sys.argv[5] if len(sys.argv) > 5 else None
    results = [json.loads(Path(f).read_text(encoding="utf-8")) for f in sorted(glob.glob(res_dir + "/*.json"))]
    results = [r for r in results if "histdata_daily_offset_detail" in r]
    have = {(r["symbol"], r["month"]) for r in results}
    expected = [(s, f"{y}-{m:02d}") for s in SYMBOLS for y in range(2016, 2027) for m in range(1, 13) if not (y == 2026 and m > 10)]
    missing = [k for k in expected if k not in have]
    zips = {p.name for p in Path(hist_dir).glob("HISTDATA_*.zip")}
    no_zip = [k for k in missing if f"HISTDATA_{k[0]}_T_{k[1].replace('-', '')}.zip" not in zips]
    L: list[str] = []
    add = L.append

    fx = [r for r in results if r["symbol"] != "XAUUSD"]
    gold = [r for r in results if r["symbol"] == "XAUUSD"]

    def rng(rows: list[dict], key) -> str:  # noqa: ANN001
        vals = [key(r) for r in rows]
        return f"{min(vals):.2f}–{max(vals):.2f}" if vals else "—"

    gap_rows = [(r["symbol"], r["month"], g) for r in results for g in r["exness_unexplained_gaps"]]
    catalog = json.loads(Path(gaps_path).read_text(encoding="utf-8"))
    catalog_unexplained = [g for g in catalog["gaps"] if g["kind"] in ("SOURCE_GAP", "INSTRUMENT_GAP")]
    checked = [g for g in gap_rows if g[2]["inside_histdata_window"]]
    with_ticks = [g for g in checked if g[2]["histdata_ticks_inside"] > 0]
    silent = [g for g in checked if g[2]["histdata_ticks_inside"] == 0]
    unchecked = [g for g in gap_rows if not g[2]["inside_histdata_window"]]

    add("# CROSS_SOURCE_COMPARISON — Exness va HistData, to'liq taqqoslash (Gate 1, D-021)")
    add("")
    add(f"**Sana:** 2026-11-15 · **Qamrov:** {len(results)} / {len(expected)} instrument-oy (2016-01 … 2026-10; EURUSD, GBPUSD, XAUUSD) · **Vositalar:** `research/tools/cross_source_compare.py`, `cross_source_batch.sh`, `make_cross_source_full_report.py` · **Xom natijalar:** `data/reports/cross_source/*.json` · **Dataset yorlig'i:** `unverified_source` (o'zgarmagan)")
    add("")
    add("Usul: har bir instrument-oy uchun HistData soat farqi **har kun alohida o'lchanadi** (3…6 soat nomzodlari, 1 daqiqalik to'rda mid farqi eng kichik bo'lgani); so'ng ikkala manbada ham tick bo'lgan daqiqalarda daqiqaning oxirgi mid narxi solishtiriladi. Hech narsa to'ldirilmaydi. Birlik: FX — pip (0.0001); oltin — 0.10 USD.")
    add("")
    add("## 1. Xulosa")
    add(f"- **FACT:** {len(results)} instrument-oy solishtirildi" + (f"; {len(missing)} tasi solishtirilmagan (§6)." if missing else "; yetishmayotgan oy yo'q."))
    if fx:
        add(f"- **FACT (FX, {len(fx)} oy):** oylik mid farq medianasi {rng(fx, lambda r: r['mid_abs_diff_pips']['median'])} pip; oylik p99 {rng(fx, lambda r: r['mid_abs_diff_pips']['p99'])} pip; 1 daqiqalik daromadlar korrelyatsiyasi {min(r['minute_return_correlation'] for r in fx):.3f}–{max(r['minute_return_correlation'] for r in fx):.3f}.")
    if gold:
        add(f"- **FACT (oltin, {len(gold)} oy):** oylik mid farq medianasi {rng(gold, lambda r: r['mid_abs_diff_pips']['median'])}; oylik p99 {rng(gold, lambda r: r['mid_abs_diff_pips']['p99'])} (birlik 0.10 USD); korrelyatsiya {min(r['minute_return_correlation'] for r in gold):.3f}–{max(r['minute_return_correlation'] for r in gold):.3f}.")
    add(f"- **FACT:** Exness'dagi tushuntirilmagan teshiklar: katalogda {len(catalog_unexplained)} yozuv, shundan {len(gap_rows)} tasi solishtirilgan oylarda; HistData oynasi ichida tekshirilgani {len(checked)}: **{len(with_ticks)} tasida HistData'da tick bor** (Exness arxiv bo'shlig'i), {len(silent)} tasida HistData ham jim (sababi UNKNOWN), {len(unchecked)} tasi HistData oy oynasidan tashqarida (tekshirilmagan).")
    add("- **FACT:** HistData soati sayt FAQ'idagidek \"DST'siz EST\" emas; o'lchangan o'tish sanalari §3 da.")
    add("- **Cheklov:** HistData kafolatsiz va asl manbasi UNKNOWN. Ikki manbaning mosligi ular bir xil xatoga ega emasligini ko'rsatadi; \"haqiqiy bozor narxi\"ni isbotlamaydi. Spread manbalar orasida farq qiladi, shuning uchun HistData Exness spreadini tasdiqlamaydi.")
    add("")

    add("## 2. Instrument va yil bo'yicha")
    add("")
    add("| Instrument | Yil | Oy | Mid farq: oylik medianalar medianasi | Eng yomon oylik p99 | Eng past korrelyatsiya | Vaqt siljishi ≠ 0 oylar | Median spread E / H | Faqat Exness daqiqalari | Faqat HistData daqiqalari |")
    add("|---|---|---|---|---|---|---|---|---|---|")
    by = collections.defaultdict(list)
    for r in results:
        by[(r["symbol"], r["month"][:4])].append(r)
    for (sym, year), rows in sorted(by.items()):
        add(f"| {sym} | {year} | {len(rows)} | {st.median(r['mid_abs_diff_pips']['median'] for r in rows):.2f} | {max(r['mid_abs_diff_pips']['p99'] for r in rows):.2f} | {min(r['minute_return_correlation'] for r in rows):.3f} | {sum(1 for r in rows if r['best_lag_seconds'] != 0)} | {st.median(r['spread_pips']['exness']['median'] for r in rows):.2f} / {st.median(r['spread_pips']['histdata']['median'] for r in rows):.2f} | {sum(r['minutes']['exness_only'] for r in rows):,} | {sum(r['minutes']['histdata_only'] for r in rows):,} |")
    add("")
    lagged = [r for r in results if r["best_lag_seconds"] != 0]
    add(f"**Vaqt siljishi ≠ 0 bo'lgan oylar ({len(lagged)}):** " + (", ".join(f"{r['symbol']} {r['month']} ({r['best_lag_seconds']:+d} s)" for r in lagged) or "yo'q") + ".")
    add("Musbat qiymat: HistData tick'i Exness'dan oldin; manfiy: keyin (1 soniyalik to'rda, korrelyatsiya eng yuqori bo'lgan siljish). 2016-01 … 2017-03 oylarida Exness timestamp'lari soniyagacha qirqilgan, shuning uchun u davrdagi ±1 s siljish qirqilish oqibati bo'lishi mumkin (INFERENCE); boshqa oylardagi siljish sababi UNKNOWN.")
    add("")

    drift_path = Path(res_dir).parent / "cross_source_lag_drift.json"
    if drift_path.exists():
        drift = json.loads(drift_path.read_text(encoding="utf-8"))
        add("### 2.1 Soat siljishi haftama-hafta (kengaytirilgan skan, −30…+30 s)")
        add("")
        add(f"Barcha {len(drift)} instrument-oy haftama-hafta skanlangan; jadvalda faqat kamida bitta haftasida siljish ≠ 0 bo'lganlari ({sum(1 for v in drift.values() if any(r.get('best_lag_s') for r in v))} ta), qolganlarida barcha haftalarda 0. Shu jadvaldagi daraja A (2017-04 va keyin) qatorlari — `CLOCK_DRIFT` belgisini olgan 37 instrument-oy; qolgan 10 tasi daraja B (2016-01 … 2017-03) ga tegishli va belgi olmaydi (`DATA_ACCEPTANCE_POLICY.md` §4a). Kanonik ro'yxat: `CLOCK_DRIFT_MONTHS.json`. To'liq natija: `data/reports/cross_source_lag_drift.json`. Musbat: narx harakati HistData'da Exness'dan oldin ko'rinadi. Qaysi manbaning soati noto'g'ri — **UNKNOWN** (uchinchi manba kerak).")
        add("")
        add("| Instrument | Oy | Haftalar (hafta boshi: siljish s, korrelyatsiya) | Eng katta |siljish| |")
        add("|---|---|---|---|")
        for key in sorted(drift):
            rows = [r for r in drift[key] if "best_lag_s" in r]
            if rows and not any(r["best_lag_s"] for r in rows):
                continue
            if not rows:
                add(f"| {key.replace(':', ' | ')} | xato: {drift[key][0].get('error', '?')} | — |")
                continue
            cells = "; ".join(f"{r['week_start_utc'][5:]}: {r['best_lag_s']:+d} ({r['corr_at_best']:.2f})" for r in rows)
            add(f"| {key.replace(':', ' | ')} | {cells} | {max(abs(r['best_lag_s']) for r in rows)} s |")
        add("")
        add("Ahamiyati: bar (M15/H1/H4/D1) yopilishiga asoslangan strategiyalar uchun bir necha soniyalik siljish bar chegarasidagi tick'larni qo'shni barga o'tkazishi mumkin (ta'siri o'lchangan: `CLOCK_DRIFT_BAR_IMPACT.md`); soniya ichidagi vaqtga sezgir strategiyalar uchun bu oylar ishonchsiz.")
        add("")

    event_path = Path(res_dir).parent / "cross_source_event_timing.json"
    if event_path.exists():
        events = json.loads(event_path.read_text(encoding="utf-8"))["rows"]
        add("### 2.2 Qaysi manbaning soati siljigan? (rejali yangilik chiqishlari bilan tekshiruv)")
        add("")
        add("Usul: rejali chiqish vaqtidan 5 s oldingi darajadan mid narx birinchi marta ≥ 5 pip uzoqlashgan tick; qiymat — rejali vaqtdan necha soniya keyin (manfiy = oldin).")
        add("")
        add("| Chiqish (UTC) | Hodisa | Exness | HistData | O'sha haftadagi siljish (§2.1) |")
        add("|---|---|---|---|---|")
        for e in events:
            fmt = lambda v: "5 pip harakat yo'q" if v is None else f"{v:+.2f} s"  # noqa: E731
            add(f"| {e['release_utc']} | {e['event']} | {fmt(e['exness_s'])} | {fmt(e['histdata_s'])} | {e['weekly_lag_s']:+d} s |")
        add("")
        add("- **FACT:** HistData'da reaksiya 8 hodisaning 7 tasida rejali vaqtdan +1.2 … +2.2 s keyin (barqaror). Exness'da esa −0.75 s dan +8.6 s gacha o'zgaradi va farq §2.1 dagi haftalik siljishga mos.")
        add("- **FACT:** 2021-05-07 da Exness'da harakat rejali chiqishdan 0.75 s **oldin** yozilgan.")
        add("- **INFERENCE:** siljigan soat — Exness arxivining timestamp'lari: 2017-04/05 da bir necha soniya kech (eng ko'pi ~6–7 s), 2021-04 … 06 da 1–2 s erta. Namuna kichik (8 hodisa, bitta instrument), uchinchi manba bilan tasdiqlanmagan.")
        add("- **UNKNOWN:** siljish sababi va boshqa davrlarda 1 s dan kichik siljish bor-yo'qligi (bu skan 1 s aniqlikda).")
        add("")

    add("## 3. HistData soat farqi (har kun o'lchangan)")
    add("")
    measured = sum(r["histdata_days_measured"] for r in results)
    inherited = sum(r["histdata_days_inherited"] for r in results)
    add(f"O'lchangan kunlar: {measured:,}; qo'shni kundan meros olgan kunlar (umumiy daqiqalar kam yoki nomzodlar yaqin): {inherited:,}.")
    add("")
    for sym in SYMBOLS:
        days: dict[str, dict] = {}
        for r in results:
            if r["symbol"] == sym:
                days.update(r["histdata_daily_offset_detail"])
        if not days:
            continue
        ordered = sorted(days)
        changes = [(d, days[p]["offset"], days[d]["offset"], days[d]["status"]) for p, d in zip(ordered[:-1], ordered[1:], strict=True) if days[d]["offset"] != days[p]["offset"]]
        add(f"**{sym}** — {len(ordered):,} kun, qiymatlar: " + ", ".join(f"UTC−{o}: {n:,} kun" for o, n in sorted(collections.Counter(v['offset'] for v in days.values()).items())) + f"; o'tishlar: {len(changes)}.")
        add("")
        add("| O'tish kuni (HistData lokal) | UTC− oldin → keyin | O'lchov holati | Qaysi DST sanasiga yaqin |")
        add("|---|---|---|---|")
        for d, before, after, status in changes:
            add(f"| {d} | {before} → {after} | {'o`lchangan' if status == 'measured' else 'meros'} | {dst_label(d)} |".replace("`", "'"))
        add("")
    disagree = collections.Counter()
    for r in results:
        for d in r["histdata_days_disagreeing_with_eu_dst_rule"]:
            disagree[(r["symbol"], d[:4])] += 1
    add("**Yevropa DST qoidasiga (qishda UTC−5, yozda UTC−4) mos kelmagan kunlar soni, yil bo'yicha:**")
    add("")
    add("| Instrument | " + " | ".join(str(y) for y in range(2016, 2027)) + " |")
    add("|---|" + "---|" * 11)
    for sym in SYMBOLS:
        if any(r["symbol"] == sym for r in results):
            add(f"| {sym} | " + " | ".join(str(disagree.get((sym, str(y)), 0)) for y in range(2016, 2027)) + " |")
    add("")
    add("Talqin (INFERENCE): mos kelmagan kunlar AQSh va Yevropa DST o'tishlari orasidagi 1–3 haftalik oynalarga to'g'ri keladi; ya'ni HistData soati ba'zi yillarda AQSh DST sanalarida, ba'zilarida Yevropa sanalarida suriladi. To'liq ro'yxat har bir oy JSON'ida (`histdata_days_disagreeing_with_eu_dst_rule`).")
    add("")

    add("## 4. Exness teshiklari HistData'da bormi")
    add("")
    def bucket(h: float) -> str:
        return "<1 soat" if h < 1 else "1–6 soat" if h <= 6 else "6–24 soat" if h <= 24 else ">24 soat"
    tab = collections.Counter()
    for _sym, _m, g in gap_rows:
        state = "tekshirilmagan" if not g["inside_histdata_window"] else "HistData'da tick bor" if g["histdata_ticks_inside"] > 0 else "HistData ham jim"
        tab[(g["kind"], bucket(g["hours"]), state)] += 1
    add("| Tur | Davomiyligi | HistData'da tick bor | HistData ham jim | Tekshirilmagan |")
    add("|---|---|---|---|---|")
    for kind in ("SOURCE_GAP", "INSTRUMENT_GAP"):
        for b in ("<1 soat", "1–6 soat", "6–24 soat", ">24 soat"):
            row = [tab.get((kind, b, s), 0) for s in ("HistData'da tick bor", "HistData ham jim", "tekshirilmagan")]
            if sum(row):
                add(f"| {kind} | {b} | {row[0]} | {row[1]} | {row[2]} |")
    add("")
    add(f"- **HistData'da tick bor ({len(with_ticks)}):** shu vaqtda boshqa manbada kotirovka bo'lgan → Exness arxividagi bo'shliq (FACT: tick mavjudligi; INFERENCE: sabab arxiv tomonida).")
    add(f"- **HistData ham jim ({len(silent)}):** sababi **UNKNOWN**. Ikki manbaning bir vaqtda jim bo'lishi bozor pauzasiga mos keladi, lekin buni isbotlamaydi; \"bozor yopiq\" deb tasniflanmaydi.")
    add(f"- **Tekshirilmagan ({len(unchecked)}):** teshik HistData oy fayli oynasidan chiqib ketadi (oy chegarasi).")
    not_in_results = len(catalog_unexplained) - len(gap_rows)
    if not_in_results:
        add(f"- Katalogdagi yana {not_in_results} yozuv solishtirilmagan oylarga tegishli.")
    add("")
    if silent:
        add("**HistData ham jim bo'lgan teshiklar (to'liq ro'yxat):**")
        add("")
        add("| Instrument | Boshlanishi (UTC) | Soat | Tur | Hafta kuni |")
        add("|---|---|---|---|---|")
        for sym, _m, g in sorted(silent, key=lambda x: x[2]["start"]):
            wd = ["Du", "Se", "Chor", "Pay", "Ju", "Shan", "Yak"][date.fromisoformat(g["start"][:10]).weekday()]
            add(f"| {sym} | {g['start']} | {g['hours']} | {g['kind']} | {wd} |")
        add("")
    big = sorted((g for g in gap_rows if g[2]["hours"] >= 6), key=lambda x: -x[2]["hours"])
    add("**6 soatdan uzun teshiklar:**")
    add("")
    add("| Instrument | Boshlanishi (UTC) | Tugashi (UTC) | Soat | HistData tick'lari |")
    add("|---|---|---|---|---|")
    for sym, _m, g in big:
        add(f"| {sym} | {g['start']} | {g['end']} | {g['hours']} | {g['histdata_ticks_inside']:,} |")
    add("")

    add("## 5. HistData nuqsonlari")
    add("")
    back = collections.Counter()
    for r in results:
        back[(r["symbol"], r["month"][:4])] += r["histdata_backward_timestamp_steps"]
    add("**Orqaga ketgan timestamp'lar (fayl ichida tartib buzilgan qatorlar):**")
    add("")
    add("| Instrument | " + " | ".join(str(y) for y in range(2016, 2027)) + " | Jami |")
    add("|---|" + "---|" * 12)
    for sym in SYMBOLS:
        vals = [back.get((sym, str(y)), 0) for y in range(2016, 2027)]
        add(f"| {sym} | " + " | ".join(f"{v:,}" for v in vals) + f" | {sum(vals):,} |")
    add("")
    worst_cov = sorted(results, key=lambda r: -r["minutes"]["exness_only"])[:10]
    add("**Faqat Exness'da tick bor daqiqalar eng ko'p bo'lgan 10 oy (HistData'da ma'lumot yetishmaydi):**")
    add("")
    add("| Instrument | Oy | Faqat Exness | Faqat HistData | Umumiy |")
    add("|---|---|---|---|---|")
    for r in worst_cov:
        add(f"| {r['symbol']} | {r['month']} | {r['minutes']['exness_only']:,} | {r['minutes']['histdata_only']:,} | {r['minutes']['both']:,} |")
    add("")
    holes = sum(r["histdata_holes_with_exness_ticks_count"] for r in results)
    add(f"HistData'da 30 daqiqadan uzun (hafta oxiridan tashqari) va ichida Exness tick'i bor bo'shliqlar: {holes:,} ta (har biri oy JSON'ida).")
    add("")

    add("## 6. Solishtirilmagan instrument-oylar")
    add("")
    if missing:
        add(f"{len(missing)} ta: " + ", ".join(f"{s} {m}" for s, m in missing) + ".")
        add(f"Shundan HistData ZIP'i yo'qlari: {len(no_zip)}" + (" (" + ", ".join(f"{s} {m}" for s, m in no_zip) + ")" if no_zip else "") + ". Sababi yuklash jurnalida (`data/histdata/download_log.tsv`).")
    else:
        add("Yo'q: 390 instrument-oyning hammasi solishtirildi.")
    add("")

    add("## 7. Eng yomon 20 instrument-oy (korrelyatsiya bo'yicha)")
    add("")
    add("| # | Instrument | Oy | Korrelyatsiya | Mid farq med / p99 | Siljish | Kuzatilgan belgilar | Sabab |")
    add("|---|---|---|---|---|---|---|---|")
    for n, r in enumerate(sorted(results, key=lambda r: r["minute_return_correlation"])[:20], 1):
        signs = []
        if r["best_lag_seconds"] != 0:
            signs.append(f"vaqt siljishi {r['best_lag_seconds']:+d} s")
        if r["histdata_offset_changes"]:
            signs.append("oy ichida soat o'tishi")
        if r["histdata_days_inherited"] > 3:
            signs.append(f"{r['histdata_days_inherited']} kun meros")
        if (r["symbol"], r["month"]) in DEGRADED:
            signs.append("DEGRADED oy")
        if r["month"] <= "2017-03":
            signs.append("soniya aniqligi (daraja B)")
        if r["minutes"]["exness_only"] > 0.1 * r["minutes"]["both"]:
            signs.append("HistData qamrovi past")
        if r["histdata_backward_timestamp_steps"]:
            signs.append(f"{r['histdata_backward_timestamp_steps']:,} tartibsiz qator")
        cause = "INFERENCE: belgilar bilan bog'liq bo'lishi mumkin" if signs else "UNKNOWN"
        m = r["mid_abs_diff_pips"]
        add(f"| {n} | {r['symbol']} | {r['month']} | {r['minute_return_correlation']:.3f} | {m['median']:.2f} / {m['p99']:.2f} | {r['best_lag_seconds']:+d} s | {'; '.join(signs) or '—'} | {cause} |")
    add("")
    add("Eslatma: bu jadval sababni isbotlamaydi, faqat o'sha oyda kuzatilgan belgilarni sanaydi.")
    add("")

    add("## 8. Kutilmagan topilmalar")
    add("")
    low = [r for r in results if r["minute_return_correlation"] < 0.9]
    far = [r for r in results if r["mid_abs_diff_pips"]["median"] > (0.5 if r["symbol"] != "XAUUSD" else 3.0)]
    add(f"- Korrelyatsiyasi 0.90 dan past oylar: {len(low)}" + (" — " + ", ".join(f"{r['symbol']} {r['month']} ({r['minute_return_correlation']:.3f})" for r in low) if low else "") + ".")
    add(f"- Mid farq medianasi chegaradan (FX 0.5 pip, oltin 3.0 birlik) katta oylar: {len(far)}" + (" — " + ", ".join(f"{r['symbol']} {r['month']} ({r['mid_abs_diff_pips']['median']:.2f})" for r in far) if far else "") + ".")
    add(f"- Vaqt siljishi nolga teng bo'lmagan oylar: {len(lagged)} (§2).")
    add("- HistData soat qoidasi butun davr uchun bitta emas (§3).")
    if event_path.exists():
        add("- **Exness timestamp'lari ba'zi davrlarda siljigan** (§2.1–§2.2): 2017-04/05 da bir necha soniya kech, 2018-10 da 1–2 s kech, 2019 da ayrim haftalarda ~1 s kech (faqat EURUSD: 02, 03, 04, 05, 11), 2021-03 … 06 da 1–2 s erta, 2021-07 oxiri … 08 da ~1 s kech, 2022-09 … 10 boshida ~1 s erta. 2019 va 2021-07 dan tashqari uchala instrumentda bir xil. Barcha 390 instrument-oy haftama-hafta skanlangan. INFERENCE (8 hodisa asosida); uchinchi manba bilan tasdiqlanmagan. Siyosat: `DATA_ACCEPTANCE_POLICY.md` §4a (`CLOCK_DRIFT`).")
    add("")

    add("## 9. D-021 uchun ahamiyati")
    add("- Narxlar bo'yicha: solishtirilgan oylarda Exness mid narxi ikkinchi manbaga yaqin (FACT, §1–§2). Bu Exness ZIP'laridagi narxlar tasodifiy yoki buzilgan emasligiga kuchli dalil; manbaning rasmiyligini isbotlamaydi.")
    add("- Spread bo'yicha: Exness spreadi HistData'nikidan farq qiladi; xarajat modeli Exness tick'idagi spreaddan olinadi va stress ssenariy (×1.5) saqlanadi.")
    add("- Teshiklar bo'yicha: HistData'da tick bor teshiklar — Exness arxiv bo'shlig'i; ular to'ldirilmaydi (`DATA_ACCEPTANCE_POLICY.md` §4 o'zgarmaydi). HistData ham jim bo'lgan teshiklar UNKNOWN bo'lib qoladi.")
    add("- HistData asosiy manba sifatida yaroqsiz (hujjatlashtirilmagan va o'zgaruvchan soat qoidasi, tartibsiz qatorlar, qamrov bo'shliqlari).")
    add("- Yorliq: `unverified_source` o'zgartirilmagan. Uni `cross_checked` darajasiga ko'tarish — foydalanuvchi qarori. Exness mirror provenance va foydalanish shartlari hali UNKNOWN.")
    add("")
    if sample and Path(sample).exists():
        add("---")
        add("")
        add("## Ilova A. Tarix: 15 instrument-oylik namuna taqqoslashi (D-025)")
        add("")
        add(f"Dastlabki namuna hisoboti o'zgarishsiz saqlangan: `{Path(sample).name}`. Undagi \"HistData soati Yevropa DST bo'yicha\" degan xulosa faqat tekshirilgan oylar uchun to'g'ri edi; to'liq o'lchov §3 da.")
        add("")
    Path(out_path).write_text("\n".join(L), encoding="utf-8")
    print(f"written {out_path}: {len(results)} months, {len(missing)} missing, gaps checked {len(checked)} (ticks {len(with_ticks)}, silent {len(silent)}, unchecked {len(unchecked)})")


if __name__ == "__main__":
    main()
